"""E-mail profissional Shelby: Brevo (HTTPS) ou SMTP, recibo, entrega e recuperação.

- Senha SMTP salva criptografada (Fernet), nunca devolvida ao painel.
- Recibo, entrega e recuperação saem por fila (email_outbox) com chave de deduplicação:
  reprocessar pagamento não duplica mensagens; SMTP nunca roda dentro da transação.
- Recuperação de senha do admin: token de uso único, validade curta, resposta
  genérica (não vaza se o e-mail existe) e 2FA preservado.
"""
import errno
import html
import json
import re
import secrets
import socket
import smtplib
import ssl
import time
import urllib.error
import urllib.request
from datetime import datetime
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from .config import BASE_URL
from .db import db, setting, audit
from .security import encrypt, decrypt, hash_password, token_hash

TZ = ZoneInfo('America/Sao_Paulo')
EMAIL_RE = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
PUBLIC_KEYS = ('smtp_enabled', 'email_method', 'brevo_from_email', 'brevo_from_name',
               'smtp_host', 'smtp_port', 'smtp_security',
               'smtp_username', 'smtp_from_email', 'smtp_from_name',
               'email_receipt_enabled', 'email_recovery_enabled')
DEFAULTS = {'smtp_enabled': 'false', 'email_method': '', 'brevo_from_email': '',
            'brevo_from_name': 'Shelby Systems', 'smtp_host': '', 'smtp_port': '587',
            'smtp_security': 'starttls', 'smtp_username': '', 'smtp_from_email': '',
            'smtp_from_name': 'Shelby Systems', 'email_receipt_enabled': 'true',
            'email_recovery_enabled': 'true'}
BREVO_ENDPOINT = 'https://api.brevo.com/v3/smtp/email'
RESET_TTL = 1800  # 30 minutos
GENERIC_RESET = {'ok': True, 'message': 'Se este e-mail estiver cadastrado, você receberá um link para redefinir a senha.'}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS email_outbox(
 id INTEGER PRIMARY KEY, kind TEXT, dedupe_key TEXT UNIQUE, recipient TEXT,
 subject TEXT, body_text TEXT, body_html TEXT DEFAULT '', status TEXT DEFAULT 'pending',
 attempts INTEGER DEFAULT 0, available REAL DEFAULT 0, created REAL,
 sent_at REAL DEFAULT 0, detail TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS email_outbox_status ON email_outbox(status, available);
CREATE TABLE IF NOT EXISTS admin_password_resets(
 token_hash TEXT PRIMARY KEY, admin_id INTEGER REFERENCES admins(id) ON DELETE CASCADE,
 created REAL, expires REAL, used INTEGER DEFAULT 0, ip TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS email_attempts(key TEXT PRIMARY KEY, failures INTEGER DEFAULT 0, until REAL DEFAULT 0);
'''


def _secret(c, key='smtp_password'):
    value = setting(c, key)
    if not value:
        return ''
    try:
        return decrypt(value)
    except Exception:
        return ''


def is_gmail_host(host):
    return (host or '').strip().lower() == 'smtp.gmail.com'


def normalize_password(host, password):
    # A senha de aplicativo do Google é exibida em blocos com espaços;
    # esses espaços não fazem parte da senha.
    password = password or ''
    return ''.join(password.split()) if is_gmail_host(host) else password


def snapshot(c):
    cfg = {k: setting(c, k, DEFAULTS[k]) for k in PUBLIC_KEYS}
    cfg['smtp_host'] = (cfg.get('smtp_host') or '').strip().lower()
    cfg['smtp_username'] = (cfg.get('smtp_username') or '').strip().lower()
    cfg['smtp_from_email'] = (cfg.get('smtp_from_email') or '').strip().lower()
    cfg['smtp_password'] = normalize_password(cfg['smtp_host'], _secret(c))
    cfg['brevo_api_key'] = _secret(c, 'brevo_api_key').strip()
    cfg['brevo_from_email'] = (cfg.get('brevo_from_email') or cfg['smtp_from_email']).strip().lower()
    cfg['brevo_from_name'] = (cfg.get('brevo_from_name') or cfg['smtp_from_name'] or 'Shelby Systems').strip()
    if cfg.get('email_method') not in ('brevo', 'smtp'):
        # Instalação nova começa no Brevo; quem já tinha SMTP ligado e
        # configurado continua nele até trocar no painel (nada é apagado).
        cfg['email_method'] = 'smtp' if (cfg['smtp_enabled'] == 'true' and cfg['smtp_host']) else 'brevo'
    try:
        cfg['smtp_port'] = int(cfg['smtp_port'] or 587)
    except (TypeError, ValueError):
        cfg['smtp_port'] = 587
    return cfg


def _method(cfg):
    method = cfg.get('email_method')
    if method in ('brevo', 'smtp'):
        return method
    return 'smtp' if cfg.get('smtp_host') else 'brevo'


def configured(cfg):
    if _method(cfg) == 'brevo':
        return bool(cfg.get('brevo_api_key') and valid_email(cfg.get('brevo_from_email') or ''))
    return bool(cfg.get('smtp_host') and cfg.get('smtp_from_email')
                and EMAIL_RE.match(cfg.get('smtp_from_email') or ''))


def enabled(cfg):
    return cfg.get('smtp_enabled') == 'true' and configured(cfg)


def valid_email(value):
    return bool(value and len(value) <= 254 and EMAIL_RE.match(value.strip()))


class SMTPConnectFailed(OSError):
    """Nenhum endereço do servidor SMTP aceitou conexão.

    Guarda as tentativas [(família, ip, errno)] para a mensagem de erro
    contar o que houve em cada uma. Sem isso, o socket.create_connection
    mostra só o erro do último endereço tentado — foi assim que um
    "Network is unreachable" (errno 101) escondeu o resto do diagnóstico.
    """

    def __init__(self, host, port, attempts):
        self.host = host
        self.port = port
        self.attempts = attempts
        chosen = next((a for a in attempts if a[0] == 'IPv4' and a[2]),
                      attempts[-1] if attempts else (None, None, None))
        detail = '; '.join(f'{family} {ip}: erro {err}'
                            for family, ip, err in attempts) or 'sem endereços'
        super().__init__(chosen[2],
                         f'Não foi possível conectar a {host}:{port} ({detail})')


def _family_label(family):
    if family == socket.AF_INET:
        return 'IPv4'
    if family == socket.AF_INET6:
        return 'IPv6'
    return str(family)


def _connect_socket(host, port, timeout=15, source_address=None):
    """Conecta tentando todos os endereços do host, IPv4 primeiro.

    Servidor sem rota IPv6 (comum em container/VPS) faz o DNS entregar
    endereço IPv6 que só dá "rede inalcançável"; preferir IPv4 e cair
    para o próximo endereço em qualquer falha resolve sem depender da
    ordem que o DNS devolve. Timeout curto por tentativa, com teto
    total igual ao timeout pedido.
    """
    if timeout is not None and not timeout:
        raise ValueError('Non-blocking socket (timeout=0) is not supported')
    if timeout is None:
        timeout = 15
    deadline = time.monotonic() + timeout
    infos = socket.getaddrinfo(host, port, socket.AF_UNSPEC, socket.SOCK_STREAM)
    seen, ordered = set(), []
    for family, socktype, proto, _canon, sockaddr in infos:
        if (family, sockaddr) in seen:
            continue
        seen.add((family, sockaddr))
        ordered.append((family, socktype, proto, sockaddr))
    # IPv4 primeiro (estável: mantém a ordem do DNS dentro de cada família).
    ordered.sort(key=lambda item: 0 if item[0] == socket.AF_INET
                 else 1 if item[0] == socket.AF_INET6 else 2)
    attempts = []
    for index, (family, socktype, proto, sockaddr) in enumerate(ordered):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            attempts.append((_family_label(family), sockaddr[0], errno.ETIMEDOUT))
            break
        attempt_timeout = remaining if index == len(ordered) - 1 else min(5.0, remaining)
        sock = None
        try:
            sock = socket.socket(family, socktype, proto)
            sock.settimeout(attempt_timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            sock.settimeout(timeout)
            return sock
        except OSError as exc:
            attempts.append((_family_label(family), sockaddr[0], exc.errno))
            if sock is not None:
                sock.close()
    raise SMTPConnectFailed(host, port, attempts)


class _SMTP(smtplib.SMTP):
    """SMTP que conecta via _connect_socket (fallback IPv4/IPv6).

    O STARTTLS da biblioteca usa server_hostname=self._host, ou seja, o
    nome original do servidor — nunca o IP conectado — então a
    verificação do certificado continua correta.
    """

    def _get_socket(self, host, port, timeout):
        return _connect_socket(host, port, timeout, self.source_address)


class _SMTP_SSL(smtplib.SMTP_SSL):
    """SMTP_SSL com o mesmo fallback; TLS verifica o hostname original."""

    def _get_socket(self, host, port, timeout):
        raw = _connect_socket(host, port, timeout, self.source_address)
        try:
            return self.context.wrap_socket(raw, server_hostname=host)
        except Exception:
            raw.close()
            raise


class BrevoError(Exception):
    def __init__(self, status, code='', message=''):
        self.status, self.code, self.message = status, code or '', message or ''
        super().__init__(f'Brevo {status} {self.code} {self.message}'.strip())


def _send_brevo(cfg, recipient, subject, body_text, body_html=''):
    payload = {
        'sender': {'name': cfg.get('brevo_from_name') or 'Shelby Systems',
                   'email': cfg['brevo_from_email']},
        'to': [{'email': recipient}],
        'subject': subject,
        'textContent': body_text,
    }
    if body_html:
        payload['htmlContent'] = body_html
    request = urllib.request.Request(
        BREVO_ENDPOINT, data=json.dumps(payload).encode(),
        headers={'api-key': cfg['brevo_api_key'], 'content-type': 'application/json',
                 'accept': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        code = message = ''
        try:
            data = json.loads(exc.read().decode('utf-8', 'replace'))
            code, message = data.get('code', ''), data.get('message', '')
        except Exception:
            pass
        raise BrevoError(exc.code, code, message) from None


def send_email(cfg, recipient, subject, body_text, body_html=''):
    """Envio síncrono por Brevo (HTTPS) ou SMTP, fora de transação."""
    if not configured(cfg):
        raise ValueError('E-mail não configurado')
    if not valid_email(recipient):
        raise ValueError('Destinatário inválido')
    if _method(cfg) == 'brevo':
        return _send_brevo(cfg, recipient, subject, body_text, body_html)
    return _send_smtp(cfg, recipient, subject, body_text, body_html)


def _send_smtp(cfg, recipient, subject, body_text, body_html=''):
    if not configured(cfg):
        raise ValueError('E-mail não configurado')
    if not valid_email(recipient):
        raise ValueError('Destinatário inválido')
    msg = EmailMessage()
    msg['From'] = f"{cfg['smtp_from_name'] or 'Shelby Systems'} <{cfg['smtp_from_email']}>"
    msg['To'] = recipient
    msg['Subject'] = subject
    msg.set_content(body_text)
    if body_html:
        msg.add_alternative(body_html, subtype='html')
    host = (cfg['smtp_host'] or '').strip().lower()
    port, security = int(cfg['smtp_port']), cfg.get('smtp_security') or 'starttls'
    context = ssl.create_default_context()
    server = None
    try:
        if security == 'ssl':
            server = _SMTP_SSL(host, port, timeout=15, context=context)
        else:
            server = _SMTP(host, port, timeout=15)
        server.ehlo()
        if security == 'starttls':
            server.starttls(context=context)
            server.ehlo()
        username = (cfg.get('smtp_username') or '').strip().lower()
        if username:
            server.login(username, normalize_password(host, cfg.get('smtp_password') or ''))
        server.send_message(msg)
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass


def friendly_error(exc, cfg=None):
    cfg = cfg or {}
    if isinstance(exc, BrevoError):
        detail = f'{exc.code} {exc.message}'.lower()
        if exc.status in (401, 403) or 'unauthorized' in detail or 'api key' in detail:
            return ('O Brevo recusou a chave. Confira se colou a chave de API completa '
                    '(começa com xkeysib-) e tente de novo.')
        if 'sender' in detail or 'from' in detail:
            return ('O Brevo recusou o remetente. No Brevo, verifique o e-mail do remetente '
                    'com o código de 6 dígitos enviado para ele e use aqui o mesmo endereço verificado.')
        if exc.status in (402, 429) or 'credit' in detail or 'limit' in detail or 'quota' in detail:
            return ('Limite de envio do Brevo atingido. No plano grátis são 300 e-mails por dia; '
                    'aguarde a virada do dia ou confira os créditos da conta.')
        if exc.status == 400:
            return ('O Brevo recusou a mensagem. Confira o e-mail do remetente verificado '
                    'e o e-mail de destino.')
        return 'O Brevo não aceitou o envio agora. Tente de novo em alguns minutos.'
    if _method(cfg) == 'brevo' and isinstance(exc, (urllib.error.URLError, TimeoutError, OSError)):
        return ('Não foi possível falar com o Brevo pela internet. '
                'Confira a conexão do servidor e tente de novo.')
    gmail = is_gmail_host(cfg.get('smtp_host'))
    port = cfg.get('smtp_port')
    alternative = ''
    if gmail and str(port) == '587':
        alternative = ' Se continuar, troque para porta 465 com segurança SSL e teste de novo; alguns servidores bloqueiam a 587.'
    elif gmail and str(port) == '465':
        alternative = ' Se continuar, troque para porta 587 com segurança TLS e teste de novo.'
    # SSLError é subclasse de OSError: precisa vir antes dos erros genéricos,
    # senão uma combinação errada de porta/segurança parece "sem conexão".
    if isinstance(exc, ssl.SSLError):
        return ('Falha de segurança (TLS/SSL): a segurança escolhida não combina com a porta. '
                'No Gmail use porta 587 com TLS ou porta 465 com SSL.' + alternative)
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        if gmail:
            return ('O Gmail recusou o login. Confira se o usuário é o seu e-mail completo '
                    '(não é o nome do aplicativo), se o remetente é esse mesmo e-mail e se a senha '
                    'colada é a senha de aplicativo de 16 caracteres.')
        return 'Usuário ou senha do e-mail recusados pelo servidor. Confira os dados e tente de novo.'
    if isinstance(exc, socket.gaierror):
        return 'Não foi possível encontrar o servidor de e-mail (DNS). Confira o endereço do servidor SMTP.'
    if isinstance(exc, SMTPConnectFailed) or getattr(exc, 'errno', None) in (
            errno.ENETUNREACH, errno.EHOSTUNREACH):
        errnos = {a[2] for a in getattr(exc, 'attempts', [])} or {exc.errno}
        if errnos & {errno.ENETUNREACH, errno.EHOSTUNREACH}:
            families = ' e '.join(sorted({a[0] for a in getattr(exc, 'attempts', [])}))
            return ('O servidor da Shelby não tem rota de saída para o servidor de e-mail '
                    f'(rede inalcançável{": " + families if families else ""}). '
                    'Não é a senha nem a configuração: '
                    'a hospedagem precisa liberar a saída para as portas 587 e 465 '
                    '(ou a rota IPv4) e aí o teste passa.' + alternative)
        if errno.ETIMEDOUT in errnos:
            return ('A conexão com o servidor de e-mail demorou demais e foi interrompida. '
                    'A porta pode estar bloqueada no servidor.' + alternative)
        if errno.ECONNREFUSED in errnos:
            return 'O servidor de e-mail recusou a conexão. Confira servidor e porta.' + alternative
        return ('Não foi possível conectar ao servidor de e-mail em nenhum endereço. '
                'Confira servidor, porta e segurança (TLS/SSL).' + alternative)
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return ('A conexão com o servidor de e-mail demorou demais e foi interrompida. '
                'A porta pode estar bloqueada no servidor.' + alternative)
    if isinstance(exc, ConnectionRefusedError):
        return 'O servidor de e-mail recusou a conexão. Confira servidor e porta.' + alternative
    if isinstance(exc, (ConnectionResetError, BrokenPipeError, smtplib.SMTPServerDisconnected)):
        return ('A conexão com o servidor de e-mail caiu durante o envio. '
                'Confira se a segurança combina com a porta (587/TLS ou 465/SSL).' + alternative)
    if isinstance(exc, smtplib.SMTPConnectError):
        return 'O servidor de e-mail recusou a abertura da conexão. Confira servidor, porta e segurança.' + alternative
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return 'O servidor recusou o destinatário. Confira o e-mail de destino.'
    if isinstance(exc, smtplib.SMTPException):
        return 'O servidor de e-mail recusou o envio. Confira usuário, remetente e configuração e tente novamente.'
    if isinstance(exc, OSError):
        return 'Não foi possível conectar ao servidor de e-mail. Confira servidor, porta e segurança (TLS/SSL).' + alternative
    return 'Falha ao enviar o e-mail. Confira a configuração e tente novamente.'


def enqueue(c, kind, dedupe_key, recipient, subject, body_text, body_html=''):
    cur = c.execute(
        'INSERT OR IGNORE INTO email_outbox(kind,dedupe_key,recipient,subject,body_text,body_html,created) '
        'VALUES(?,?,?,?,?,?,?)', (kind, dedupe_key, recipient, subject, body_text, body_html, time.time()))
    return bool(cur.rowcount)


def money(cents):
    return ('R$ %.2f' % (cents / 100)).replace('.', ',')


def enqueue_receipt(c, order_id):
    """Recibo de compra aprovada. Idempotente por pedido; sem e-mail, só registra."""
    cfg = snapshot(c)
    if not enabled(cfg) or cfg.get('email_receipt_enabled') != 'true':
        return False
    order = c.execute(
        'SELECT o.*,cu.name,cu.email,coalesce(p.tier,a.name,p.service) AS service,p.days '
        'FROM orders o JOIN customers cu ON cu.id=o.customer_id '
        'LEFT JOIN plans p ON p.id=o.plan_id LEFT JOIN apps a ON a.id=o.app_id WHERE o.id=?',
        (order_id,)).fetchone()
    if not order or not valid_email(order['email'] or ''):
        return False
    service = order['service'] or 'Produto Shelby Systems'
    if order['days']:
        service += f" · {order['days']} dias"
    date = datetime.now(TZ).strftime('%d/%m/%Y às %H:%M')
    area = f'{BASE_URL}/cliente' if BASE_URL.startswith('https://') else ''
    text = (f"Olá, {order['name']}!\n\nPagamento confirmado na Shelby Systems.\n\n"
            f"Pedido: #{order['id']}\nProduto/serviço: {service}\nValor: {money(order['amount'])}\nData: {date}\n\n"
            + (f"Sua entrega fica guardada na Área do Cliente: {area}\n\n" if area else '')
            + 'Precisa de ajuda? Toque em Suporte no atendimento Shelby.\n\nShelby Systems')
    body_html = (
        '<div style="font-family:Arial,sans-serif;background:#061225;color:#eef7ff;padding:32px;border-radius:16px;max-width:560px;margin:auto">'
        '<div style="color:#e8c36b;font-weight:bold;letter-spacing:2px">SHELBY SYSTEMS</div>'
        '<h2 style="margin:12px 0">✅ Pagamento confirmado</h2>'
        f"<p>Olá, {html.escape(order['name'])}! Seu pagamento foi aprovado.</p>"
        '<table style="width:100%;border-collapse:collapse;margin:16px 0">'
        f"<tr><td style='padding:8px;border-bottom:1px solid #1d3a5f'>Pedido</td><td style='padding:8px;border-bottom:1px solid #1d3a5f'><b>#{order['id']}</b></td></tr>"
        f"<tr><td style='padding:8px;border-bottom:1px solid #1d3a5f'>Produto/serviço</td><td style='padding:8px;border-bottom:1px solid #1d3a5f'>{html.escape(service)}</td></tr>"
        f"<tr><td style='padding:8px;border-bottom:1px solid #1d3a5f'>Valor</td><td style='padding:8px;border-bottom:1px solid #1d3a5f'><b>{money(order['amount'])}</b></td></tr>"
        f"<tr><td style='padding:8px'>Data</td><td style='padding:8px'>{date}</td></tr></table>"
        + (f'<p><a href="{area}" style="background:#42d9f2;color:#04101f;padding:12px 20px;border-radius:10px;text-decoration:none;font-weight:bold">Acessar minha Área do Cliente</a></p>' if area else '')
        + '<p style="color:#9fc3e8">Sua entrega fica guardada na Área do Cliente. Precisa de ajuda? Toque em <b>Suporte</b> no atendimento Shelby.</p></div>')
    return enqueue(c, 'receipt', f'receipt:order:{order_id}', order['email'].strip(),
                   f'Pagamento confirmado · Pedido #{order_id} · Shelby Systems', text, body_html)


def enqueue_delivery(c, order_id, title, content):
    """Enfileira a entrega liberada para o comprador, uma vez por pedido."""
    cfg = snapshot(c)
    if not enabled(cfg) or not content:
        return False
    order = c.execute(
        'SELECT o.id,cu.name,cu.email FROM orders o '
        'JOIN customers cu ON cu.id=o.customer_id WHERE o.id=?', (order_id,)
    ).fetchone()
    if not order or not valid_email(order['email'] or ''):
        return False
    name = order['name'] or 'cliente'
    area = f'{BASE_URL}/cliente' if BASE_URL.startswith('https://') else ''
    text = (
        f'Olá, {name}!\n\nSua compra foi liberada e a entrega está disponível.\n\n'
        f'Pedido: #{order_id}\nProduto: {title}\n\n{content}\n\n'
        + (f'Você também pode consultar na Área do Cliente: {area}\n\n' if area else '')
        + 'Guarde este e-mail. Se precisar de ajuda, fale com o Suporte Shelby.\n\n'
        'Shelby Systems'
    )
    body_html = (
        '<div style="font-family:Arial,sans-serif;background:#061225;color:#eef7ff;padding:32px;border-radius:16px;max-width:560px;margin:auto">'
        '<div style="color:#e8c36b;font-weight:bold;letter-spacing:2px">SHELBY SYSTEMS</div>'
        '<h2 style="margin:12px 0">Sua entrega está liberada</h2>'
        f'<p>Olá, {html.escape(name)}! Sua compra foi liberada.</p>'
        f'<p><b>Pedido #{order_id}</b><br>{html.escape(title)}</p>'
        '<div style="white-space:pre-wrap;background:#0d203c;padding:16px;border-radius:10px;color:#eef7ff">'
        f'{html.escape(content)}</div>'
        + (f'<p><a href="{html.escape(area)}" style="background:#42d9f2;color:#04101f;padding:12px 20px;border-radius:10px;text-decoration:none;font-weight:bold">Acessar minha Área do Cliente</a></p>' if area else '')
        + '<p style="color:#9fc3e8">Guarde este e-mail. Se precisar de ajuda, fale com o Suporte Shelby.</p></div>'
    )
    return enqueue(c, 'delivery', f'delivery:order:{order_id}', order['email'].strip(),
                   f'Entrega liberada · Pedido #{order_id} · Shelby Systems', text, body_html)


def process_outbox(limit=10):
    """Drena a fila (housekeeping). Retry com espera crescente, até 5 tentativas."""
    now = time.time()
    with db() as c:
        cfg = snapshot(c)
        if not enabled(cfg):
            return 0
        rows = c.execute(
            'SELECT * FROM email_outbox WHERE status IN ("pending","failed") AND available<=? AND attempts<5 '
            'ORDER BY id LIMIT ?', (now, limit)).fetchall()
        ids = [r['id'] for r in rows]
        for row in rows:
            c.execute('UPDATE email_outbox SET status="sending",attempts=attempts+1 WHERE id=?', (row['id'],))
    sent = 0
    for row in rows:
        try:
            send_email(cfg, row['recipient'], row['subject'], row['body_text'], row['body_html'])
            with db() as c:
                c.execute('UPDATE email_outbox SET status="sent",sent_at=?,detail="" WHERE id=?', (time.time(), row['id']))
            sent += 1
        except Exception as exc:
            attempts = row['attempts'] + 1
            with db() as c:
                c.execute('UPDATE email_outbox SET status=?,available=?,detail=? WHERE id=?',
                          ('failed' if attempts >= 5 else 'pending',
                           time.time() + min(3600, 60 * (2 ** attempts)),
                           friendly_error(exc, cfg)[:300], row['id']))
    return sent


class EmailConfig(BaseModel):
    smtp_enabled: bool = False
    email_method: str = Field(default='', max_length=10)
    brevo_api_key: str = Field(default='', max_length=500)
    brevo_from_email: str = Field(default='', max_length=254)
    brevo_from_name: str = Field(default='Shelby Systems', max_length=80)
    clear_brevo_key: bool = False
    smtp_host: str = Field(default='', max_length=200)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: str = Field(default='starttls', max_length=10)
    smtp_username: str = Field(default='', max_length=200)
    smtp_password: str = Field(default='', max_length=500)
    smtp_from_email: str = Field(default='', max_length=254)
    smtp_from_name: str = Field(default='Shelby Systems', max_length=80)
    email_receipt_enabled: bool = True
    email_recovery_enabled: bool = True
    clear_password: bool = False


class TestBody(BaseModel):
    recipient: str = Field(default='', max_length=254)


class ResetRequest(BaseModel):
    email: str = Field(max_length=254)


class ResetConfirm(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=12, max_length=200)
    confirm_password: str = Field(min_length=12, max_length=200)


RECOVER_PAGE = '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Recuperar senha · Shelby Systems</title>
<style>body{margin:0;font-family:Inter,"Segoe UI",Arial;background:#061225;color:#eef7ff;display:grid;place-items:center;min-height:100vh}
.card{width:min(92vw,420px);background:#0b1c34;border:1px solid #1d3a5f;border-radius:18px;padding:28px}
.brand{color:#e8c36b;font-weight:800;letter-spacing:2px}label{display:block;margin:14px 0 6px;color:#9fc3e8}
input{width:100%;box-sizing:border-box;padding:12px;border-radius:10px;border:1px solid #2b4a73;background:#07142e;color:#fff;font-size:16px}
button{width:100%;margin-top:18px;padding:13px;border:0;border-radius:11px;background:#42d9f2;color:#04101f;font-weight:800;cursor:pointer}
#msg{min-height:22px;color:#9fc3e8}</style></head><body><main class="card">
<div class="brand">SHELBY SYSTEMS</div><h1>Recuperar senha</h1>
<div id="request"><p>Informe o e-mail do administrador. Se ele estiver cadastrado, enviaremos um link seguro.</p>
<label>E-mail</label><input id="email" type="email" autocomplete="email">
<button id="send">Enviar link de recuperação</button></div>
<div id="confirm" hidden><p>Defina uma nova senha (mínimo 12 caracteres). Se você usa autenticação em duas etapas, ela continua valendo.</p>
<label>Nova senha</label><input id="pw" type="password" autocomplete="new-password">
<label>Confirmar senha</label><input id="pw2" type="password" autocomplete="new-password">
<button id="save">Salvar nova senha</button></div><p id="msg" role="status"></p></main>
<script>
const q=new URLSearchParams(location.search),token=q.get('token')||'';
if(token){history.replaceState(null,'',location.pathname);document.getElementById('request').hidden=true;document.getElementById('confirm').hidden=false}
const msg=t=>document.getElementById('msg').textContent=t;
async function post(url,body){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.detail||'Não foi possível concluir. Tente novamente.');return d}
document.getElementById('send').onclick=async()=>{try{const d=await post('/auth/password-reset/request',{email:document.getElementById('email').value});msg(d.message)}catch(e){msg(e.message)}};
document.getElementById('save').onclick=async()=>{try{await post('/auth/password-reset/confirm',{token,new_password:document.getElementById('pw').value,confirm_password:document.getElementById('pw2').value});msg('Senha alterada. Volte à tela de login para entrar.')}catch(e){msg(e.message)}};
</script></body></html>'''


def register(app, require_admin):
    @app.get('/api/email/config')
    def email_config(s=Depends(require_admin)):
        with db() as c:
            cfg = snapshot(c)
            result = {k: cfg[k] for k in PUBLIC_KEYS}
            result['smtp_port'] = cfg['smtp_port']
            for k in ('smtp_enabled', 'email_receipt_enabled', 'email_recovery_enabled'):
                result[k] = cfg[k] == 'true'
            result['password_configured'] = bool(setting(c, 'smtp_password'))
            result['brevo_key_configured'] = bool(setting(c, 'brevo_api_key'))
            result['configured'] = configured(cfg)
            admin = c.execute('SELECT email FROM admins WHERE id=?', (s['admin_id'],)).fetchone()
            result['admin_email'] = admin['email'] if admin else ''
            result['queue'] = {r['status']: r['n'] for r in c.execute(
                'SELECT status,count(*) n FROM email_outbox GROUP BY status')}
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})

    @app.put('/api/email/config')
    def email_config_put(body: EmailConfig, s=Depends(require_admin)):
        if body.email_method and body.email_method not in ('brevo', 'smtp'):
            raise HTTPException(422, 'Método de envio inválido. Escolha Brevo ou Gmail/SMTP.')
        method = body.email_method
        if not method:
            # Cliente antigo sem o campo: mantém o método já salvo; sem
            # nada salvo, SMTP preenchido continua SMTP e o resto é Brevo.
            with db() as c:
                method = setting(c, 'email_method') or ('smtp' if body.smtp_host.strip() else 'brevo')
        brevo_from = body.brevo_from_email.strip().lower()
        if brevo_from and not valid_email(brevo_from):
            raise HTTPException(422, 'E-mail do remetente do Brevo inválido.')
        host = body.smtp_host.strip().lower()
        username = body.smtp_username.strip().lower()
        from_email = body.smtp_from_email.strip().lower()
        if is_gmail_host(host):
            if not username and valid_email(from_email):
                username = from_email
            if username and not valid_email(username):
                raise HTTPException(422, 'No Gmail, o usuário é o seu e-mail completo, não o nome do aplicativo. Corrija o campo Usuário.')
            if from_email and username and from_email != username:
                raise HTTPException(422, 'No Gmail, usuário e e-mail do remetente precisam ser o mesmo e-mail. Deixe os dois iguais e teste de novo.')
        if host and (any(ch.isspace() for ch in host) or '://' in host or '/' in host):
            raise HTTPException(422, 'Servidor SMTP inválido. Use só o endereço, ex.: smtp.seuprovedor.com')
        if body.smtp_security not in ('starttls', 'ssl', 'none'):
            raise HTTPException(422, 'Segurança inválida. Escolha TLS, SSL ou nenhuma.')
        if body.smtp_from_email and not valid_email(body.smtp_from_email):
            raise HTTPException(422, 'E-mail do remetente inválido.')
        if body.smtp_enabled and method == 'smtp' and not (host and valid_email(body.smtp_from_email)):
            raise HTTPException(422, 'Para ligar o e-mail, preencha servidor SMTP e e-mail do remetente.')
        if body.smtp_enabled and method == 'brevo' and not valid_email(brevo_from):
            raise HTTPException(422, 'Para ligar o e-mail pelo Brevo, preencha o e-mail do remetente verificado.')
        if body.smtp_enabled and method == 'brevo' and not body.brevo_api_key.strip() and not body.clear_brevo_key:
            with db() as c:
                if not setting(c, 'brevo_api_key'):
                    raise HTTPException(422, 'Para ligar o e-mail pelo Brevo, cole a chave de API.')
        values = {'smtp_enabled': str(body.smtp_enabled).lower(), 'email_method': method,
                  'brevo_from_email': brevo_from,
                  'brevo_from_name': body.brevo_from_name.strip() or 'Shelby Systems',
                  'smtp_host': host,
                  'smtp_port': str(body.smtp_port), 'smtp_security': body.smtp_security,
                  'smtp_username': username,
                  'smtp_from_email': from_email,
                  'smtp_from_name': body.smtp_from_name.strip() or 'Shelby Systems',
                  'email_receipt_enabled': str(body.email_receipt_enabled).lower(),
                  'email_recovery_enabled': str(body.email_recovery_enabled).lower()}
        with db() as c:
            for key, value in values.items():
                c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, value))
            if body.clear_brevo_key:
                c.execute("DELETE FROM settings WHERE key='brevo_api_key'")
            elif body.brevo_api_key.strip():
                c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',
                          ('brevo_api_key', encrypt(body.brevo_api_key.strip())))
            if body.clear_password:
                c.execute("DELETE FROM settings WHERE key='smtp_password'")
            elif body.smtp_password:
                c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',
                          ('smtp_password', encrypt(normalize_password(host, body.smtp_password))))
            audit(c, str(s['admin_id']), 'email_config_updated',
                  'ligado' if body.smtp_enabled else 'desligado')
        return {'ok': True}

    @app.post('/api/email/test')
    def email_test(body: TestBody, s=Depends(require_admin)):
        with db() as c:
            cfg = snapshot(c)
            admin = c.execute('SELECT email FROM admins WHERE id=?', (s['admin_id'],)).fetchone()
            recipient = (body.recipient or '').strip().lower() or (admin['email'] if admin else '')
            if not configured(cfg):
                raise HTTPException(422, 'Configure a chave do Brevo e o e-mail do remetente verificado antes de testar.'
                                    if cfg.get('email_method') == 'brevo' else
                                    'Configure servidor SMTP e e-mail do remetente antes de testar.')
            if not valid_email(recipient):
                raise HTTPException(422, 'Informe um e-mail de destino válido para o teste.')
            audit(c, str(s['admin_id']), 'email_test_sent', recipient)
        try:
            send_email(cfg, recipient, 'Teste de e-mail · Shelby Systems',
                       'Este é um e-mail de teste da Shelby Systems.\n\n'
                       'Se você recebeu esta mensagem, o envio de recibos e recuperação de senha está funcionando.')
        except Exception as exc:
            raise HTTPException(400, friendly_error(exc, cfg))
        return {'ok': True, 'message': f'E-mail de teste enviado para {recipient}. Confira a caixa de entrada e o spam.'}

    @app.get('/recuperar-senha', response_class=HTMLResponse)
    def recover_page():
        return HTMLResponse(RECOVER_PAGE)

    @app.post('/auth/password-reset/request')
    def reset_request(body: ResetRequest, request: Request):
        email = body.email.strip().lower()
        ip = request.client.host if request.client else 'unknown'
        with db() as c:
            cfg = snapshot(c)
            key = f'reset:{ip}:{email}'
            attempt = c.execute('SELECT * FROM email_attempts WHERE key=?', (key,)).fetchone()
            limited = bool(attempt and attempt['until'] > time.time())
            count = (attempt['failures'] if attempt and attempt['until'] > time.time() - 3600 else 0) + 1
            c.execute('INSERT OR REPLACE INTO email_attempts VALUES(?,?,?)',
                      (key, count, time.time() + 3600 if count >= 5 else time.time()))
            admin = c.execute('SELECT id,email FROM admins WHERE email=?', (email,)).fetchone()
            if (admin and not limited and enabled(cfg)
                    and cfg.get('email_recovery_enabled') == 'true'
                    and BASE_URL.startswith('https://')):
                c.execute('UPDATE admin_password_resets SET used=1 WHERE admin_id=? AND used=0', (admin['id'],))
                token = secrets.token_urlsafe(32)
                c.execute('INSERT INTO admin_password_resets VALUES(?,?,?,?,0,?)',
                          (token_hash(token), admin['id'], time.time(), time.time() + RESET_TTL, ip))
                link = f'{BASE_URL}/recuperar-senha?token={token}'
                enqueue(c, 'password_reset', f'reset:{token_hash(token)[:24]}', admin['email'],
                        'Recuperação de senha · Shelby Systems',
                        'Recebemos um pedido para redefinir a senha do painel Shelby Systems.\n\n'
                        f'Abra este link em até 30 minutos: {link}\n\n'
                        'Se não foi você, ignore este e-mail. Sua autenticação em duas etapas continua valendo.')
                audit(c, 'system', 'password_reset_requested', admin['id'])
        # Fila drena já, fora da transação; resposta é sempre a mesma.
        try:
            process_outbox(5)
        except Exception:
            pass
        return GENERIC_RESET

    @app.post('/auth/password-reset/confirm')
    def reset_confirm(body: ResetConfirm):
        if body.new_password != body.confirm_password:
            raise HTTPException(422, 'As senhas não conferem.')
        with db() as c:
            row = c.execute(
                'SELECT * FROM admin_password_resets WHERE token_hash=? AND used=0 AND expires>?',
                (token_hash(body.token), time.time())).fetchone()
            if not row:
                raise HTTPException(400, 'Link inválido ou expirado. Peça um novo link de recuperação.')
            cur = c.execute('UPDATE admin_password_resets SET used=1 WHERE token_hash=? AND used=0',
                            (row['token_hash'],))
            if not cur.rowcount:
                raise HTTPException(400, 'Link inválido ou expirado. Peça um novo link de recuperação.')
            c.execute('UPDATE admins SET password=? WHERE id=?',
                      (hash_password(body.new_password), row['admin_id']))
            c.execute('DELETE FROM sessions WHERE admin_id=?', (row['admin_id'],))
            audit(c, 'system', 'password_reset_completed', row['admin_id'])
        return {'ok': True, 'message': 'Senha alterada. Entre novamente no painel.'}
