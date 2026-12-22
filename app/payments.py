"""Pix automático: Mercado Pago, Asaas e Efí, com confirmação por consulta à API.

O webhook só serve de gatilho: o pagamento é sempre reconsultado no provedor antes de
liberar o pedido. Sem provedor configurado, o fluxo manual (chave + comprovante) continua.
"""
import base64
import html
import os
import secrets
import tempfile
import time
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from .config import BASE_URL
from .db import db, setting, audit, queue
from .notifications import notify
from .security import encrypt, decrypt
from .email_smtp import enqueue_receipt

TZ = ZoneInfo('America/Sao_Paulo')
PROVIDERS = {
    'manual': 'Pix manual (chave + comprovante)',
    'mercadopago': 'Mercado Pago',
    'asaas': 'Asaas',
    'efi': 'Efí (Gerencianet)',
}
SECRET_KEYS = {'mp_access_token', 'asaas_api_key', 'efi_client_id', 'efi_client_secret', 'efi_certificate'}
PUBLIC_KEYS = {'payment_provider', 'asaas_sandbox', 'efi_sandbox', 'efi_pix_key', 'asaas_pix_key', 'pix_expiration_minutes'}
TIMEOUT = 12

SCHEMA = '''
CREATE TABLE IF NOT EXISTS pix_charges(
 id INTEGER PRIMARY KEY, order_id INTEGER, provider TEXT, external_id TEXT DEFAULT '',
 amount INTEGER, copy_paste TEXT DEFAULT '', qr_base64 TEXT DEFAULT '', ticket_url TEXT DEFAULT '',
 public_token TEXT UNIQUE, status TEXT DEFAULT 'pending', paid_amount INTEGER DEFAULT 0,
 created REAL, expires REAL, paid_at REAL DEFAULT 0, last_check REAL DEFAULT 0, detail TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS pix_charges_order ON pix_charges(order_id);
CREATE INDEX IF NOT EXISTS pix_charges_status ON pix_charges(status);
'''


class PaymentError(Exception):
    pass


# ---------------------------------------------------------------- configuração

def secret(c, key):
    value = setting(c, key)
    if not value:
        return ''
    try:
        return decrypt(value)
    except Exception:
        return ''


def provider_of(c):
    value = setting(c, 'payment_provider') or 'manual'
    return value if value in PROVIDERS else 'manual'


def configured(c, provider=None):
    provider = provider or provider_of(c)
    if provider == 'mercadopago':
        return bool(secret(c, 'mp_access_token'))
    if provider == 'asaas':
        return bool(secret(c, 'asaas_api_key') and (setting(c, 'asaas_pix_key') or setting(c, 'pix_key')))
    if provider == 'efi':
        return all(secret(c, k) for k in ('efi_client_id', 'efi_client_secret', 'efi_certificate')) and bool(setting(c, 'efi_pix_key') or setting(c, 'pix_key'))
    return False


def automatic_enabled(c):
    provider = provider_of(c)
    return provider != 'manual' and configured(c, provider)


def expiration_minutes(c):
    try:
        value = int(setting(c, 'pix_expiration_minutes') or 30)
    except ValueError:
        value = 30
    return max(10, min(value, 1440))


def webhook_secret(c):
    value = setting(c, 'payment_webhook_secret')
    if not value:
        value = secrets.token_urlsafe(24)
        c.execute('INSERT OR REPLACE INTO settings VALUES("payment_webhook_secret",?)', (value,))
    return value


def webhook_url(c, provider):
    if not BASE_URL.startswith('https://'):
        return ''
    return f'{BASE_URL}/api/payments/webhook/{provider}/{webhook_secret(c)}'


def snapshot(c):
    """Leitura do ambiente para o provedor, feita dentro da transação."""
    return {
        'provider': provider_of(c),
        'mp_access_token': secret(c, 'mp_access_token'),
        'asaas_api_key': secret(c, 'asaas_api_key'),
        'asaas_sandbox': setting(c, 'asaas_sandbox') == 'true',
        'asaas_pix_key': setting(c, 'asaas_pix_key') or setting(c, 'pix_key'),
        'efi_client_id': secret(c, 'efi_client_id'),
        'efi_client_secret': secret(c, 'efi_client_secret'),
        'efi_certificate': secret(c, 'efi_certificate'),
        'efi_sandbox': setting(c, 'efi_sandbox') == 'true',
        'efi_pix_key': setting(c, 'efi_pix_key') or setting(c, 'pix_key'),
        'minutes': expiration_minutes(c),
        'webhook_mp': webhook_url(c, 'mercadopago'),
        'pix_name': setting(c, 'pix_name') or 'Shelby Systems',
    }


def cents(value):
    return int(round(float(value) * 100))


def clean_b64(value):
    value = value or ''
    return value.split(',', 1)[1] if value.startswith('data:') else value


def api_error(response):
    try:
        data = response.json()
        detail = data.get('message') or data.get('error_description') or data.get('mensagem') or (data.get('errors') or [{}])[0].get('description') or data.get('detail') or ''
    except Exception:
        detail = ''
    return PaymentError(f'HTTP {response.status_code}{": " + str(detail)[:160] if detail else ""}')


# ---------------------------------------------------------------- Mercado Pago

def mp_create(cfg, order_id, amount, description, email, name):
    expires = datetime.now(TZ) + timedelta(minutes=cfg['minutes'])
    body = {
        'transaction_amount': round(amount / 100, 2),
        'description': description[:200],
        'payment_method_id': 'pix',
        'external_reference': f'shelby-order-{order_id}',
        'date_of_expiration': expires.strftime('%Y-%m-%dT%H:%M:%S.000%z')[:-2] + ':' + expires.strftime('%z')[-2:],
        'payer': {'email': email or f'cliente{order_id}@shelbyplay.com.br', 'first_name': (name or 'Cliente').split()[0][:40]},
    }
    if cfg['webhook_mp']:
        body['notification_url'] = cfg['webhook_mp']
    headers = {'Authorization': 'Bearer ' + cfg['mp_access_token'], 'X-Idempotency-Key': f'shelby-{order_id}-{uuid.uuid4().hex}'}
    r = httpx.post('https://api.mercadopago.com/v1/payments', json=body, headers=headers, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise api_error(r)
    data = r.json()
    tx = (data.get('point_of_interaction') or {}).get('transaction_data') or {}
    if not tx.get('qr_code'):
        raise PaymentError('Mercado Pago não retornou o código Pix. Confira se a conta tem chave Pix cadastrada.')
    return {'external_id': str(data['id']), 'copy_paste': tx['qr_code'], 'qr_base64': tx.get('qr_code_base64', ''), 'ticket_url': tx.get('ticket_url', ''), 'expires': expires.timestamp()}


def mp_status(cfg, charge):
    r = httpx.get('https://api.mercadopago.com/v1/payments/' + charge['external_id'], headers={'Authorization': 'Bearer ' + cfg['mp_access_token']}, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise api_error(r)
    data = r.json()
    if data.get('status') == 'approved':
        return 'paid', cents(data.get('transaction_amount') or 0)
    if data.get('status') in ('cancelled', 'rejected', 'refunded', 'charged_back'):
        return 'cancelled', 0
    return 'pending', 0


def mp_test(cfg):
    r = httpx.get('https://api.mercadopago.com/users/me', headers={'Authorization': 'Bearer ' + cfg['mp_access_token']}, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise api_error(r)
    data = r.json()
    return f'Conta {data.get("nickname") or data.get("id")} conectada.'


# ---------------------------------------------------------------- Asaas

def asaas_base(cfg):
    return 'https://api-sandbox.asaas.com/v3' if cfg['asaas_sandbox'] else 'https://api.asaas.com/v3'


def asaas_headers(cfg):
    return {'access_token': cfg['asaas_api_key'], 'User-Agent': 'ShelbyPlay/2.4'}


def asaas_create(cfg, order_id, amount, description, email, name):
    seconds = cfg['minutes'] * 60
    body = {'addressKey': cfg['asaas_pix_key'], 'description': description[:140], 'value': round(amount / 100, 2), 'format': 'ALL',
            'expirationSeconds': seconds, 'allowsMultiplePayments': False, 'externalReference': f'shelby-order-{order_id}'}
    r = httpx.post(asaas_base(cfg) + '/pix/qrCodes/static', json=body, headers=asaas_headers(cfg), timeout=TIMEOUT)
    if r.status_code >= 300:
        raise api_error(r)
    data = r.json()
    if not data.get('payload'):
        raise PaymentError('Asaas não retornou o código Pix. Confira a chave Pix cadastrada na conta Asaas.')
    return {'external_id': data['id'], 'copy_paste': data['payload'], 'qr_base64': data.get('encodedImage', ''), 'ticket_url': '', 'expires': time.time() + seconds}


def asaas_status(cfg, charge):
    since = datetime.fromtimestamp(charge['created'], TZ).strftime('%Y-%m-%d')
    params = {'billingType': 'PIX', 'dateCreated[ge]': since, 'limit': 100}
    r = httpx.get(asaas_base(cfg) + '/payments', params=params, headers=asaas_headers(cfg), timeout=TIMEOUT)
    if r.status_code >= 300:
        raise api_error(r)
    for item in r.json().get('data', []):
        if item.get('pixQrCodeId') == charge['external_id'] and item.get('status') in ('RECEIVED', 'CONFIRMED', 'RECEIVED_IN_CASH'):
            return 'paid', cents(item.get('value') or 0)
    return 'pending', 0


def asaas_test(cfg):
    r = httpx.get(asaas_base(cfg) + '/myAccount/commercialInfo', headers=asaas_headers(cfg), timeout=TIMEOUT)
    if r.status_code >= 300:
        r2 = httpx.get(asaas_base(cfg) + '/finance/balance', headers=asaas_headers(cfg), timeout=TIMEOUT)
        if r2.status_code >= 300:
            raise api_error(r2)
        return 'Conta Asaas conectada.'
    data = r.json()
    return f'Conta Asaas {data.get("name") or data.get("companyName") or ""} conectada.'.replace('  ', ' ')


# ---------------------------------------------------------------- Efí

def efi_base(cfg):
    return 'https://pix-h.api.efipay.com.br' if cfg['efi_sandbox'] else 'https://pix.api.efipay.com.br'


class EfiClient:
    """Converte o certificado .p12 para PEM temporário (mTLS) e obtém o token OAuth."""

    def __enter__(self):
        return self

    def __init__(self, cfg):
        from cryptography.hazmat.primitives.serialization import pkcs12, Encoding, PrivateFormat, NoEncryption
        try:
            key, cert, extra = pkcs12.load_key_and_certificates(base64.b64decode(cfg['efi_certificate']), None)
        except Exception:
            raise PaymentError('Certificado Efí inválido. Envie o arquivo .p12 gerado na conta Efí, sem senha.')
        pem = key.private_bytes(Encoding.PEM, PrivateFormat.TraditionalOpenSSL, NoEncryption()) + cert.public_bytes(Encoding.PEM)
        for item in extra or []:
            pem += item.public_bytes(Encoding.PEM)
        fd, self.path = tempfile.mkstemp(suffix='.pem')
        os.write(fd, pem)
        os.close(fd)
        os.chmod(self.path, 0o600)
        self.client = httpx.Client(base_url=efi_base(cfg), cert=self.path, timeout=TIMEOUT)
        r = self.client.post('/oauth/token', json={'grant_type': 'client_credentials'}, auth=(cfg['efi_client_id'], cfg['efi_client_secret']))
        if r.status_code >= 300:
            self.close()
            raise api_error(r)
        self.client.headers['Authorization'] = 'Bearer ' + r.json()['access_token']

    def close(self):
        try:
            self.client.close()
        except Exception:
            pass
        try:
            os.unlink(self.path)
        except OSError:
            pass

    def __exit__(self, *exc):
        self.close()


def efi_txid(order_id):
    return (f'shelby{order_id}' + secrets.token_hex(16))[:32]


def efi_create(cfg, order_id, amount, description, email, name):
    txid = efi_txid(order_id)
    seconds = cfg['minutes'] * 60
    body = {'calendario': {'expiracao': seconds}, 'valor': {'original': f'{amount / 100:.2f}'}, 'chave': cfg['efi_pix_key'], 'solicitacaoPagador': description[:140]}
    with EfiClient(cfg) as efi:
        r = efi.client.put('/v2/cob/' + txid, json=body)
        if r.status_code >= 300:
            raise api_error(r)
        data = r.json()
        image = ''
        loc = (data.get('loc') or {}).get('id')
        if loc:
            q = efi.client.get(f'/v2/loc/{loc}/qrcode')
            if q.status_code < 300:
                image = clean_b64(q.json().get('imagemQrcode', ''))
    if not data.get('pixCopiaECola'):
        raise PaymentError('Efí não retornou o código Pix.')
    return {'external_id': txid, 'copy_paste': data['pixCopiaECola'], 'qr_base64': image, 'ticket_url': '', 'expires': time.time() + seconds}


def efi_status(cfg, charge):
    with EfiClient(cfg) as efi:
        r = efi.client.get('/v2/cob/' + charge['external_id'])
        if r.status_code >= 300:
            raise api_error(r)
        data = r.json()
    if data.get('status') == 'CONCLUIDA':
        return 'paid', sum(cents(p.get('valor') or 0) for p in data.get('pix') or []) or cents((data.get('valor') or {}).get('original') or 0)
    if data.get('status', '').startswith('REMOVIDA'):
        return 'cancelled', 0
    return 'pending', 0


def efi_test(cfg):
    with EfiClient(cfg):
        pass
    return 'Credenciais e certificado Efí aceitos.'


CREATE = {'mercadopago': mp_create, 'asaas': asaas_create, 'efi': efi_create}
STATUS = {'mercadopago': mp_status, 'asaas': asaas_status, 'efi': efi_status}
TEST = {'mercadopago': mp_test, 'asaas': asaas_test, 'efi': efi_test}


# ---------------------------------------------------------------- cobrança e confirmação

def public_link(charge):
    return f'{BASE_URL}/pix/{charge["public_token"]}' if BASE_URL.startswith('https://') else ''


def charge_for_order(c, order, customer, description):
    """Reaproveita a cobrança pendente do pedido ou cria uma nova no provedor configurado."""
    current = c.execute('SELECT * FROM pix_charges WHERE order_id=? AND status="pending" AND amount=? AND expires>? ORDER BY id DESC LIMIT 1', (order['id'], order['amount'], time.time() + 120)).fetchone()
    if current:
        return current
    cfg = snapshot(c)
    provider = cfg['provider']
    if provider not in CREATE or not configured(c, provider):
        raise PaymentError('Pix automático não configurado')
    created = CREATE[provider](cfg, order['id'], order['amount'], description, customer['email'] if customer else '', customer['name'] if customer else '')
    c.execute('UPDATE pix_charges SET status="replaced" WHERE order_id=? AND status="pending"', (order['id'],))
    charge_id = c.execute('INSERT INTO pix_charges(order_id,provider,external_id,amount,copy_paste,qr_base64,ticket_url,public_token,created,expires) VALUES(?,?,?,?,?,?,?,?,?,?)',
                          (order['id'], provider, created['external_id'], order['amount'], created['copy_paste'], clean_b64(created['qr_base64']), created['ticket_url'], secrets.token_urlsafe(18), time.time(), created['expires'])).lastrowid
    audit(c, 'system', 'pix_charge_created', f'{order["id"]}:{provider}')
    return c.execute('SELECT * FROM pix_charges WHERE id=?', (charge_id,)).fetchone()


def confirm(c, charge, paid_amount):
    """Marca a cobrança e o pedido como pagos. Idempotente."""
    if charge['status'] == 'paid':
        return False
    c.execute('UPDATE pix_charges SET status="paid",paid_amount=?,paid_at=? WHERE id=?', (paid_amount, time.time(), charge['id']))
    order = c.execute('SELECT o.*,cu.name FROM orders o LEFT JOIN customers cu ON cu.id=o.customer_id WHERE o.id=?', (charge['order_id'],)).fetchone()
    if not order or order['status'] not in ('awaiting_payment', 'review'):
        return False
    provider = PROVIDERS.get(charge['provider'], charge['provider'])
    value = f'R$ {paid_amount / 100:.2f}'.replace('.', ',')
    if paid_amount + 1 < order['amount']:
        c.execute('UPDATE orders SET status="review" WHERE id=?', (order['id'],))
        notify(c, f'Pix com valor menor · pedido #{order["id"]}', f'Cliente: {order["name"]}\nRecebido: {value} via {provider}\nEsperado: R$ {order["amount"] / 100:.2f}\nConfira antes de entregar.')
        queue(c, order['channel'], order['peer'], '⚠️ Recebemos um Pix com valor diferente do pedido. Nossa equipe vai conferir e falar com você.', [['support', '🛠️ Suporte']], kind='important')
        return True
    cur=c.execute('UPDATE orders SET status="paid" WHERE id=? AND status IN ("awaiting_payment","review")', (order['id'],))
    if not cur.rowcount:
        return False
    enqueue_receipt(c, order['id'])
    # Webhook/consulta do Pix: mesma conta automática da liberação manual.
    from .client_area import issue_account_access_email
    customer = c.execute('SELECT * FROM customers WHERE id=?', (order['customer_id'],)).fetchone()
    if customer:
        issue_account_access_email(c, customer, f"order:{order['id']}:account-access")
    audit(c, 'system', 'order_paid_automatic', order['id'])
    from .delivery import after_payment
    delivery = after_payment(c, order['id'])
    if delivery['state'] == 'delivered':
        notify(c, f'💰 Pix confirmado e entregue · pedido #{order["id"]}', f'Cliente: {order["name"]}\nValor: {value} via {provider}\nEntrega automática liberada na Área do Cliente.')
    elif delivery['state'] == 'pending_config':
        notify(c, f'💰 Pix confirmado · pedido #{order["id"]} pendente de configuração', f'Cliente: {order["name"]}\nValor: {value} via {provider}\nFalta cadastrar o conteúdo de entrega do produto no painel; o cliente ainda não recebeu a entrega.')
        queue(c, order['channel'], order['peer'], f'✅ Pagamento confirmado automaticamente! Recebemos {value}.\n\nEstamos finalizando a liberação do seu produto e avisamos aqui assim que estiver na sua Área do Cliente.', [['support', '🛠️ Suporte']], kind='important')
    else:
        notify(c, f'💰 Pix confirmado · pedido #{order["id"]}', f'Cliente: {order["name"]}\nValor: {value} via {provider}\nConfirmado automaticamente pelo banco. Entregue o acesso em Pedidos.')
        queue(c, order['channel'], order['peer'], f'✅ Pagamento confirmado automaticamente! Recebemos {value}.\n\nNossa equipe já está preparando seu acesso ou renovação e você recebe aqui em instantes.', [['support', '🛠️ Suporte']], kind='important')
    return True


def check_charge(charge_id):
    """Consulta o provedor fora da transação e confirma se pago. Retorna o estado."""
    with db() as c:
        charge = c.execute('SELECT * FROM pix_charges WHERE id=?', (charge_id,)).fetchone()
        if not charge:
            return 'missing'
        if charge['status'] != 'pending':
            return charge['status']
        cfg = snapshot(c)
        c.execute('UPDATE pix_charges SET last_check=? WHERE id=?', (time.time(), charge_id))
    try:
        state, paid = STATUS[charge['provider']](cfg, charge)
    except Exception as exc:
        with db() as c:
            c.execute('UPDATE pix_charges SET detail=? WHERE id=?', (str(exc)[:200], charge_id))
        return 'error'
    with db() as c:
        charge = c.execute('SELECT * FROM pix_charges WHERE id=?', (charge_id,)).fetchone()
        if state == 'paid':
            confirm(c, charge, paid)
        elif state == 'cancelled':
            c.execute('UPDATE pix_charges SET status="cancelled" WHERE id=? AND status="pending"', (charge_id,))
        elif charge['expires'] + 600 < time.time():
            c.execute('UPDATE pix_charges SET status="expired" WHERE id=? AND status="pending"', (charge_id,))
            return 'expired'
    return state


def poll_pending(limit=15):
    """Chamado pelo housekeeping (thread): consulta cobranças pendentes a cada ~30 s."""
    now = time.time()
    with db() as c:
        rows = c.execute('SELECT id,created FROM pix_charges WHERE status="pending" AND last_check<? ORDER BY last_check LIMIT ?', (now - 30, limit)).fetchall()
    results = {}
    for row in rows:
        # Após 2 horas da criação, reduz a frequência para a cada 10 minutos.
        if now - row['created'] > 7200:
            with db() as c:
                last = c.execute('SELECT last_check FROM pix_charges WHERE id=?', (row['id'],)).fetchone()['last_check']
            if now - last < 600:
                continue
        results[row['id']] = check_charge(row['id'])
    return results


# ---------------------------------------------------------------- rotas

PIX_PAGE = '''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Pagamento Pix · Shelby Systems</title><link rel="stylesheet" href="/static/shelby-play/pix.css?v=2.4.0"></head>
<body><main class="pix-card"><span class="pix-eyebrow">SHELBY SYSTEMS · PIX</span><h1>Pedido #{order}</h1><p class="pix-amount">{amount}</p>{status}
{qr}<label>Pix copia e cola<textarea id="pix-code" readonly>{code}</textarea></label><button id="pix-copy" type="button">Copiar código Pix</button>
<p class="pix-note">Pague no app do seu banco. A confirmação é automática e chega no seu WhatsApp ou Telegram.</p><p class="pix-foot">Favorecido: {name}</p></main><script src="/static/shelby-play/pix.js?v=2.4.0"></script></body></html>'''


def register(app, require_admin):
    @app.get('/pix/{token}', response_class=HTMLResponse)
    def pix_page(token: str):
        if len(token) > 64:
            raise HTTPException(404)
        with db() as c:
            charge = c.execute('SELECT * FROM pix_charges WHERE public_token=?', (token,)).fetchone()
            if not charge:
                raise HTTPException(404, 'Cobrança não encontrada')
            name = setting(c, 'pix_name') or 'Shelby Systems'
        paid = charge['status'] == 'paid'
        expired = charge['status'] in ('expired', 'cancelled', 'replaced') or (charge['status'] == 'pending' and charge['expires'] < time.time())
        status = '<p class="pix-status ok">✅ Pagamento confirmado</p>' if paid else '<p class="pix-status off">Este código expirou. Volte ao chat e gere um novo.</p>' if expired else f'<p class="pix-status">Válido até {datetime.fromtimestamp(charge["expires"], TZ).strftime("%d/%m %H:%M")}</p>'
        qr = f'<img class="pix-qr" alt="QR Code Pix" src="data:image/png;base64,{html.escape(charge["qr_base64"])}">' if charge['qr_base64'] and not (paid or expired) else ''
        body = PIX_PAGE.format(order=charge['order_id'], amount=f'R$ {charge["amount"] / 100:.2f}'.replace('.', ','), status=status, qr=qr,
                               code=html.escape(charge['copy_paste'] if not (paid or expired) else ''), name=html.escape(name))
        return HTMLResponse(body, headers={'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex'})

    @app.post('/api/payments/webhook/{provider}/{token}')
    async def payment_webhook(provider: str, token: str, request: Request):
        with db() as c:
            expected = setting(c, 'payment_webhook_secret')
        if provider not in STATUS or not expected or not secrets.compare_digest(token, expected):
            raise HTTPException(404)
        try:
            data = await request.json()
        except Exception:
            data = {}
        external = ''
        if provider == 'mercadopago':
            external = str((data.get('data') or {}).get('id') or request.query_params.get('data.id') or request.query_params.get('id') or '')
        elif provider == 'asaas':
            external = str((data.get('payment') or {}).get('pixQrCodeId') or '')
        elif provider == 'efi':
            external = str(((data.get('pix') or [{}])[0]).get('txid') or '')
        import asyncio
        with db() as c:
            rows = c.execute('SELECT id FROM pix_charges WHERE provider=? AND status="pending" AND (?="" OR external_id=?) ORDER BY id DESC LIMIT 5', (provider, external, external)).fetchall()
        for row in rows:
            await asyncio.to_thread(check_charge, row['id'])
        return {'ok': True}

    @app.get('/api/payments/config')
    def payments_config(s=Depends(require_admin)):
        with db() as c:
            result = {k: setting(c, k) for k in PUBLIC_KEYS}
            result['payment_provider'] = provider_of(c)
            result['secrets'] = {k: bool(setting(c, k)) for k in SECRET_KEYS}
            result['providers'] = PROVIDERS
            result['configured'] = {p: configured(c, p) for p in CREATE}
            result['automatic'] = automatic_enabled(c)
            result['webhooks'] = {p: webhook_url(c, p) for p in ('mercadopago', 'asaas')}
            result['pix_expiration_minutes'] = str(expiration_minutes(c))
            stats = c.execute('SELECT COUNT(*) total,SUM(status="paid") paid,SUM(CASE WHEN status="paid" THEN paid_amount ELSE 0 END) amount FROM pix_charges WHERE created>?', (time.time() - 30 * 86400,)).fetchone()
            result['stats'] = {'total': stats['total'] or 0, 'paid': stats['paid'] or 0, 'amount': stats['amount'] or 0}
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})

    @app.put('/api/payments/config')
    def payments_config_put(body: dict, s=Depends(require_admin)):
        with db() as c:
            for key, value in body.items():
                value = str(value if value is not None else '').strip()
                if key in PUBLIC_KEYS:
                    if key == 'payment_provider' and value not in PROVIDERS:
                        raise HTTPException(400, 'Provedor inválido')
                    if key in ('asaas_sandbox', 'efi_sandbox') and value not in ('true', 'false'):
                        raise HTTPException(400, 'Use true ou false')
                    if key == 'pix_expiration_minutes' and (not value.isdigit() or not 10 <= int(value) <= 1440):
                        raise HTTPException(400, 'Validade do Pix: 10 a 1440 minutos')
                    if len(value) > 200:
                        raise HTTPException(400, 'Valor excessivo')
                    c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, value))
                elif key in SECRET_KEYS and value:
                    if key == 'efi_certificate':
                        if len(value) > 40000:
                            raise HTTPException(400, 'Certificado muito grande')
                        try:
                            base64.b64decode(value, validate=True)
                        except Exception:
                            raise HTTPException(400, 'Certificado inválido')
                    elif len(value) > 500:
                        raise HTTPException(400, 'Credencial muito longa')
                    c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, encrypt(value)))
            provider = provider_of(c)
            if provider != 'manual' and not configured(c, provider):
                raise HTTPException(400, f'Preencha as credenciais do {PROVIDERS[provider]} antes de ativar. As demais alterações foram mantidas.')
            webhook_secret(c)
            audit(c, str(s['admin_id']), 'payments_config_updated', provider)
        return {'ok': True}

    @app.post('/api/payments/test')
    def payments_test(body: dict, s=Depends(require_admin)):
        provider = body.get('provider', '')
        with db() as c:
            if provider not in TEST:
                raise HTTPException(400, 'Escolha Mercado Pago, Asaas ou Efí')
            if not configured(c, provider):
                raise HTTPException(400, 'Credenciais incompletas para ' + PROVIDERS[provider])
            cfg = snapshot(c)
        try:
            message = TEST[provider](cfg)
        except PaymentError as exc:
            raise HTTPException(400, 'Falha na conexão: ' + str(exc))
        except httpx.HTTPError:
            raise HTTPException(400, 'Não foi possível conectar ao provedor agora.')
        return {'ok': True, 'message': message}

    @app.post('/api/payments/orders/{order_id}/check')
    def payments_check_order(order_id: int, s=Depends(require_admin)):
        with db() as c:
            row = c.execute('SELECT id FROM pix_charges WHERE order_id=? ORDER BY id DESC LIMIT 1', (order_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Pedido sem cobrança automática')
        return {'status': check_charge(row['id'])}
