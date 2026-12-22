"""Área do Cliente: login principal por e-mail + senha, telefone + código como
alternativa, painel com plano/validade/histórico, renovação e suporte."""
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .config import WORKER_TOKEN, COOKIE_SECURE, DATA, BASE_URL
from .security import hash_password, verify_password
from .db import setting, queue, audit

SCHEMA = '''
CREATE TABLE IF NOT EXISTS client_otps(id INTEGER PRIMARY KEY, phone TEXT, code_hash TEXT, ip TEXT DEFAULT '',
 created REAL, expires REAL, attempts INTEGER DEFAULT 0, used INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS client_otps_phone ON client_otps(phone);
CREATE TABLE IF NOT EXISTS client_sessions(token TEXT PRIMARY KEY, customer_id INTEGER, created REAL, expires REAL, ip TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS client_credentials(customer_id INTEGER PRIMARY KEY REFERENCES customers(id) ON DELETE CASCADE,
 email TEXT UNIQUE, password_hash TEXT, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS client_password_resets(token_hash TEXT PRIMARY KEY,
 customer_id INTEGER REFERENCES customers(id) ON DELETE CASCADE, created REAL, expires REAL,
 used INTEGER DEFAULT 0, ip TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS client_login_attempts(key TEXT PRIMARY KEY, failures INTEGER DEFAULT 0,
 locked_until REAL DEFAULT 0, updated REAL DEFAULT 0);
'''
COOKIE = 'shelby_cliente'
SESSION_DAYS = 30
OTP_TTL = 300
OTP_ATTEMPTS = 5
OTP_COOLDOWN = 60
OTP_PER_PHONE_HOUR = 5
OTP_PER_IP_HOUR = 15
GENERIC_RESET = 'Se este e-mail estiver cadastrado, você receberá um link para definir ou redefinir sua senha.'
RESET_TTL = 1800
ACCOUNT_LINK_TTL = 86400  # link de boas-vindas pós-compra: 24 horas
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 900
SESSION_DAYS_SHORT = 1
_DUMMY_PASSWORD_HASH = ('00' * 16) + ':' + ('00' * 64)
GENERIC = 'Se este número tiver cadastro na Shelby Systems, você receberá um código de 6 dígitos no WhatsApp (ou Telegram) em instantes.'
STATUSES = {'awaiting_payment': 'Aguardando Pix', 'review': 'Aguardando conferência', 'paid': 'Pagamento confirmado',
            'fulfilled': 'Entregue', 'cancelled': 'Cancelado'}


def upgrade(c):
    cols = {r['name'] for r in c.execute('PRAGMA table_info(tickets)')}
    if 'origin' not in cols:
        c.execute("ALTER TABLE tickets ADD COLUMN origin TEXT DEFAULT 'bot'")
    if 'subject' not in cols:
        c.execute("ALTER TABLE tickets ADD COLUMN subject TEXT DEFAULT ''")
    c.execute("INSERT OR IGNORE INTO settings VALUES('client_area_enabled','false')")


def enabled(c):
    return setting(c, 'client_area_enabled') == 'true'


def normalize_phone(raw):
    digits = re.sub(r'\D', '', str(raw or ''))
    if len(digits) in (10, 11):
        digits = '55' + digits
    return digits if 12 <= len(digits) <= 15 else ''


def phone_variants(phone):
    out = [phone]
    if phone.startswith('55') and len(phone) == 13 and phone[4] == '9':
        out.append(phone[:4] + phone[5:])
    elif phone.startswith('55') and len(phone) == 12:
        out.append(phone[:4] + '9' + phone[4:])
    return out


def find_customer(c, phone):
    for p in phone_variants(phone):
        row = c.execute('SELECT * FROM customers WHERE (phone=? OR contact_phone=?) AND coalesce(archived,0)=0 ORDER BY ever_client DESC, id LIMIT 1', (p, p)).fetchone()
        if row:
            return row
    return None


def normalize_email(raw):
    email = str(raw or '').strip().lower()
    return email if len(email) <= 254 and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email) else ''


def find_customer_by_email(c, email):
    if not email:
        return None
    return c.execute(
        "SELECT * FROM customers WHERE lower(coalesce(email,''))=? AND coalesce(archived,0)=0 "
        'ORDER BY ever_client DESC, id LIMIT 1', (email,)).fetchone()


def credential_for(c, customer_id):
    try:
        return c.execute('SELECT * FROM client_credentials WHERE customer_id=?', (customer_id,)).fetchone()
    except Exception:
        return None


def has_password(c, customer_id):
    row = credential_for(c, customer_id)
    return bool(row and row['password_hash'])


def create_session(c, customer, ip='', remember=True):
    token = secrets.token_urlsafe(32)
    days = SESSION_DAYS if remember else SESSION_DAYS_SHORT
    c.execute('INSERT INTO client_sessions(token,customer_id,created,expires,ip) VALUES(?,?,?,?,?)',
              (token_hash(token), customer['id'], time.time(), time.time() + days * 86400, ip))
    return token, days


def _validate_password(password, confirm=None):
    password = str(password or '')
    if len(password) < 8 or len(password) > 200:
        raise ClientError(400, 'Use uma senha com pelo menos 8 caracteres.')
    if confirm is not None and password != str(confirm or ''):
        raise ClientError(400, 'As senhas não conferem.')
    return password


def set_password(c, customer, email, password, confirm=None):
    email = normalize_email(email or customer['email'])
    if not email:
        raise ClientError(400, 'Informe um e-mail válido para entrar na Área do Cliente.')
    password = _validate_password(password, confirm)
    other = c.execute('SELECT customer_id FROM client_credentials WHERE email=? AND customer_id<>?',
                      (email, customer['id'])).fetchone()
    other_customer = find_customer_by_email(c, email)
    if other or (other_customer and other_customer['id'] != customer['id']):
        raise ClientError(409, 'Este e-mail já está em uso em outra conta.')
    now = time.time()
    c.execute('INSERT INTO client_credentials(customer_id,email,password_hash,created,updated) VALUES(?,?,?,?,?) '
              'ON CONFLICT(customer_id) DO UPDATE SET email=excluded.email,'
              'password_hash=excluded.password_hash,updated=excluded.updated',
              (customer['id'], email, hash_password(password), now, now))
    c.execute('UPDATE customers SET email=? WHERE id=?', (email, customer['id']))
    audit(c, 'cliente', 'client_password_set', customer['id'])
    return {'ok': True, 'email': email, 'has_password': True}


def login_email(c, raw_email, password, remember=True, ip=''):
    email = normalize_email(raw_email)
    invalid = ClientError(401, 'E-mail ou senha inválidos. Confira e tente novamente.')
    if not email or not password:
        raise invalid
    key = hashlib.sha256(f'{ip}|{email}'.encode()).hexdigest()
    now = time.time()
    attempt = c.execute('SELECT * FROM client_login_attempts WHERE key=?', (key,)).fetchone()
    if attempt and attempt['locked_until'] > now:
        raise ClientError(429, 'Muitas tentativas. Aguarde alguns minutos e tente novamente.')
    customer = find_customer_by_email(c, email)
    cred = credential_for(c, customer['id']) if customer else None
    ok = verify_password(str(password), cred['password_hash'] if cred else _DUMMY_PASSWORD_HASH)
    if not customer or not cred or not ok:
        failures = (attempt['failures'] if attempt and now - attempt['updated'] < 3600 else 0) + 1
        locked = now + LOGIN_LOCK_SECONDS if failures >= LOGIN_MAX_FAILURES else 0
        c.execute('INSERT OR REPLACE INTO client_login_attempts VALUES(?,?,?,?)', (key, failures, locked, now))
        c.commit()
        raise invalid
    c.execute('DELETE FROM client_login_attempts WHERE key=?', (key,))
    token, days = create_session(c, customer, ip, bool(remember))
    audit(c, 'cliente', 'client_login_email', customer['id'])
    return token, customer, days


def ensure_customer_account(c, name, raw_email, raw_phone):
    """Cria/reaproveita a conta só após compra confirmada/liberação do Master.

    Não é cadastro público: quem chama é a confirmação de pagamento ou a
    liberação manual. E-mail e telefone de pessoas diferentes bloqueiam a
    liberação para o Master conferir, sem misturar contas.
    """
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:100]
    email = normalize_email(raw_email)
    phone = normalize_phone(raw_phone)
    if len(name) < 2:
        raise ClientError(400, 'Informe o nome completo do comprador.')
    if not email:
        raise ClientError(400, 'Informe um e-mail válido para enviar o acesso.')
    if not phone:
        raise ClientError(400, 'Informe o telefone com DDD do comprador.')
    by_email = c.execute(
        "SELECT * FROM customers WHERE lower(coalesce(email,''))=? ORDER BY ever_client DESC,id LIMIT 1",
        (email,)).fetchone()
    by_phone = None
    for variant in phone_variants(phone):
        by_phone = c.execute(
            'SELECT * FROM customers WHERE phone=? OR contact_phone=? '
            'ORDER BY ever_client DESC,id LIMIT 1', (variant, variant)).fetchone()
        if by_phone:
            break
    if by_email and by_phone and by_email['id'] != by_phone['id']:
        raise ClientError(409, 'E-mail e telefone pertencem a cadastros diferentes. Confira no Master antes de liberar.')
    customer = by_email or by_phone
    if customer:
        current_phone = str(customer['phone'] or '')
        # Não troca um telefone/identidade já válido; só completa quando falta
        # ou quando era apenas uma identidade provisória do Telegram.
        phone_value = phone if (not current_phone or current_phone.startswith('tg:')) else current_phone
        c.execute(
            'UPDATE customers SET name=?,email=?,phone=?,contact_phone=?,ever_client=1,archived=0 WHERE id=?',
            (name, email, phone_value, phone, customer['id']))
        audit(c, 'system', 'client_account_linked_after_purchase', customer['id'])
        return c.execute('SELECT * FROM customers WHERE id=?', (customer['id'],)).fetchone(), False
    cid = c.execute(
        'INSERT INTO customers(phone,name,ever_client,email,contact_phone,devices) VALUES(?,?,1,?,?,1)',
        (phone, name, email, phone)).lastrowid
    audit(c, 'system', 'client_account_created_after_purchase', cid)
    return c.execute('SELECT * FROM customers WHERE id=?', (cid,)).fetchone(), True


def issue_account_access_email(c, customer, dedupe_key):
    """Envia acesso pós-compra. Sem senha: link seguro p/ definir (24 h).

    Idempotente por dedupe_key. Retorna True se o e-mail já estava ou ficou
    na fila; False quando e-mail/BASE_URL ainda não estão configurados.
    """
    email = normalize_email(customer['email'] if customer else '')
    if not customer or not email or not BASE_URL.startswith('https://'):
        return False
    if c.execute('SELECT 1 FROM email_outbox WHERE dedupe_key=?', (dedupe_key,)).fetchone():
        return True
    from .email_smtp import enqueue, snapshot, enabled as email_enabled
    cfg = snapshot(c)
    if not email_enabled(cfg) or cfg.get('email_recovery_enabled') != 'true':
        return False
    first = str(customer['name'] or 'Cliente').split()[0]
    if has_password(c, customer['id']):
        queued = enqueue(
            c, 'client_account_ready', dedupe_key, email,
            'Sua conta Shelby Systems está liberada',
            f'Olá, {first}!\n\nSua compra foi confirmada e sua Área do Cliente Shelby Systems '
            f'já está liberada.\n\nEntre com seu e-mail e senha: {BASE_URL}/cliente\n\n'
            'Se precisar, você também pode entrar com telefone e código. '
            'Nunca pedimos sua senha por mensagem.\n\nShelby Systems')
    else:
        now = time.time()
        c.execute('UPDATE client_password_resets SET used=1 WHERE customer_id=? AND used=0',
                  (customer['id'],))
        token = secrets.token_urlsafe(32)
        c.execute('INSERT INTO client_password_resets VALUES(?,?,?,?,0,?)',
                  (token_hash(token), customer['id'], now, now + ACCOUNT_LINK_TTL, ''))
        link = f'{BASE_URL}/cliente?reset={token}'
        queued = enqueue(
            c, 'client_account_welcome', dedupe_key, email,
            'Sua conta Shelby Systems foi criada',
            f'Olá, {first}!\n\nSua compra foi confirmada e sua conta na Área do Cliente '
            'Shelby Systems foi criada automaticamente.\n\n'
            f'Defina sua senha neste link seguro, válido por 24 horas: {link}\n\n'
            'Depois, entre com e-mail e senha. Telefone e código continuam como alternativa. '
            'Se você não fez esta compra, ignore este e-mail e fale com o suporte. '
            'Nunca pedimos sua senha por mensagem.\n\nShelby Systems')
        if not queued:
            c.execute('DELETE FROM client_password_resets WHERE token_hash=?', (token_hash(token),))
    if queued:
        audit(c, 'system', 'client_account_access_email_queued', customer['id'])
    return bool(queued)


def request_password_reset(c, raw_email, ip=''):
    email = normalize_email(raw_email)
    if email:
        key = hashlib.sha256(f'reset|{ip}|{email}'.encode()).hexdigest()
        now = time.time()
        attempt = c.execute('SELECT * FROM client_login_attempts WHERE key=?', (key,)).fetchone()
        failures = (attempt['failures'] if attempt and now - attempt['updated'] < 3600 else 0) + 1
        limited = failures > 5
        c.execute('INSERT OR REPLACE INTO client_login_attempts VALUES(?,?,?,?)',
                  (key, failures, now + 3600 if limited else 0, now))
        customer = find_customer_by_email(c, email)
        if customer and not limited and BASE_URL.startswith('https://'):
            from .email_smtp import enqueue, snapshot, enabled as email_enabled
            cfg = snapshot(c)
            if email_enabled(cfg) and cfg.get('email_recovery_enabled') == 'true':
                c.execute('UPDATE client_password_resets SET used=1 WHERE customer_id=? AND used=0', (customer['id'],))
                token = secrets.token_urlsafe(32)
                c.execute('INSERT INTO client_password_resets VALUES(?,?,?,?,0,?)',
                          (token_hash(token), customer['id'], now, now + RESET_TTL, ip))
                link = f'{BASE_URL}/cliente?reset={token}'
                enqueue(c, 'client_password_reset', f'client-reset:{token_hash(token)[:24]}', email,
                        'Defina sua senha · Shelby Systems',
                        f'Olá, {customer["name"]}!\n\nRecebemos um pedido para definir ou redefinir '
                        'a senha da sua Área do Cliente Shelby Systems.\n\n'
                        f'Abra este link em até 30 minutos: {link}\n\n'
                        'Se não foi você, ignore este e-mail. Nunca pedimos sua senha por mensagem.')
                audit(c, 'cliente', 'client_password_reset_requested', customer['id'])
    return {'ok': True, 'message': GENERIC_RESET}


def confirm_password_reset(c, token, password, confirm):
    password = _validate_password(password, confirm)
    row = c.execute('SELECT * FROM client_password_resets WHERE token_hash=? AND used=0 AND expires>?',
                    (token_hash(str(token or '')), time.time())).fetchone()
    if not row:
        raise ClientError(400, 'Link inválido ou expirado. Peça um novo link.')
    customer = c.execute('SELECT * FROM customers WHERE id=? AND coalesce(archived,0)=0', (row['customer_id'],)).fetchone()
    if not customer or not normalize_email(customer['email']):
        raise ClientError(400, 'Link inválido ou expirado. Peça um novo link.')
    cur = c.execute('UPDATE client_password_resets SET used=1 WHERE token_hash=? AND used=0', (row['token_hash'],))
    if not cur.rowcount:
        raise ClientError(400, 'Link inválido ou expirado. Peça um novo link.')
    set_password(c, customer, customer['email'], password)
    c.execute('DELETE FROM client_sessions WHERE customer_id=?', (customer['id'],))
    audit(c, 'cliente', 'client_password_reset_completed', customer['id'])
    return {'ok': True, 'message': 'Senha definida. Bem-vindo(a) à sua Área do Cliente.', '_customer': customer}


def code_hash(phone, code):
    return hmac.new(WORKER_TOKEN.encode(), f'{phone}:{code}'.encode(), hashlib.sha256).hexdigest()


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _connected(c, channel):
    if c.execute("SELECT 1 FROM connections WHERE channel=? AND status='connected'", (channel,)).fetchone():
        return True
    try:
        return bool(c.execute("SELECT 1 FROM service_accounts WHERE channel=? AND status='connected' AND enabled=1 AND purpose!='robots'", (channel,)).fetchone())
    except Exception:
        return False


def delivery_target(c, customer):
    """WhatsApp do bot como canal principal; Telegram como alternativa."""
    ids = {r['channel']: r['peer'] for r in c.execute('SELECT channel,peer FROM identities WHERE customer_id=? ORDER BY rowid DESC', (customer['id'],))}
    wa = ids.get('whatsapp') or (f'{customer["phone"]}@c.us' if customer['phone'] else '')
    tg = ids.get('telegram')
    if wa and (_connected(c, 'whatsapp') or not tg):
        return 'whatsapp', wa
    if tg:
        return 'telegram', tg
    return None, None


class ClientError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


def request_otp(c, raw_phone, ip=''):
    phone = normalize_phone(raw_phone)
    if not phone:
        raise ClientError(400, 'Informe o telefone com DDD (ex.: 62 99999-9999).')
    now = time.time()
    last = c.execute('SELECT created FROM client_otps WHERE phone=? ORDER BY id DESC LIMIT 1', (phone,)).fetchone()
    if last and now - last['created'] < OTP_COOLDOWN:
        raise ClientError(429, f'Aguarde {int(OTP_COOLDOWN - (now - last["created"])) + 1} s para pedir um novo código.')
    if c.execute('SELECT count(*) FROM client_otps WHERE phone=? AND created>?', (phone, now - 3600)).fetchone()[0] >= OTP_PER_PHONE_HOUR:
        raise ClientError(429, 'Muitos códigos solicitados. Tente novamente em 1 hora.')
    if ip and c.execute('SELECT count(*) FROM client_otps WHERE ip=? AND created>?', (ip, now - 3600)).fetchone()[0] >= OTP_PER_IP_HOUR:
        raise ClientError(429, 'Muitos códigos solicitados. Tente novamente em 1 hora.')
    code = f'{secrets.randbelow(1000000):06d}'
    c.execute('UPDATE client_otps SET used=1 WHERE phone=? AND used=0', (phone,))
    c.execute('INSERT INTO client_otps(phone,code_hash,ip,created,expires) VALUES(?,?,?,?,?)', (phone, code_hash(phone, code), ip, now, now + OTP_TTL))
    customer = find_customer(c, phone)
    if customer:
        channel, peer = delivery_target(c, customer)
        if channel:
            queue(c, channel, peer, f'🔐 Seu código de acesso à Área do Cliente Shelby Systems: {code}\n\nVálido por 5 minutos. Não compartilhe este código com ninguém, nem com a nossa equipe.')
            audit(c, 'cliente', 'client_otp_sent', f'{customer["id"]}:{channel}')
    return {'ok': True, 'message': GENERIC}


def verify_otp(c, raw_phone, code, ip='', remember=True):
    phone = normalize_phone(raw_phone)
    code = re.sub(r'\D', '', str(code or ''))
    invalid = ClientError(400, 'Código inválido ou expirado. Peça um novo código.')
    if not phone or len(code) != 6:
        raise invalid
    row = c.execute('SELECT * FROM client_otps WHERE phone=? AND used=0 AND expires>? ORDER BY id DESC LIMIT 1', (phone, time.time())).fetchone()
    if not row:
        raise invalid
    if row['attempts'] >= OTP_ATTEMPTS:
        c.execute('UPDATE client_otps SET used=1 WHERE id=?', (row['id'],))
        c.commit()  # persiste o bloqueio mesmo com a exceção (que desfaz a transação)
        raise invalid
    if not hmac.compare_digest(row['code_hash'], code_hash(phone, code)):
        c.execute('UPDATE client_otps SET attempts=attempts+1, used=CASE WHEN attempts+1>=? THEN 1 ELSE 0 END WHERE id=?', (OTP_ATTEMPTS, row['id']))
        c.commit()  # a tentativa errada precisa contar
        raise invalid
    c.execute('UPDATE client_otps SET used=1 WHERE id=?', (row['id'],))
    customer = find_customer(c, phone)
    if not customer:
        raise invalid
    token, days = create_session(c, customer, ip, bool(remember))
    audit(c, 'cliente', 'client_login', customer['id'])
    return token, customer, days


def session_customer(c, token):
    if not token:
        return None
    s = c.execute('SELECT customer_id FROM client_sessions WHERE token=? AND expires>?', (token_hash(token), time.time())).fetchone()
    return c.execute('SELECT * FROM customers WHERE id=?', (s['customer_id'],)).fetchone() if s else None


def parse_expiry(value):
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        for fmt in ['%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d/%m/%Y']:
            try:
                d = datetime.strptime(value, fmt)
                if fmt == '%d/%m/%Y':
                    d = d.replace(hour=23, minute=59, second=59)
                break
            except ValueError:
                continue
        else:
            return None
    return (d if d.tzinfo else d.replace(tzinfo=ZoneInfo('America/Sao_Paulo'))).timestamp()


def tier_of(customer):
    if customer['plan'] in ('Start', 'Premium', 'Family'):
        return customer['plan']
    devices = customer['devices'] or 1
    return 'Start' if devices == 1 else 'Premium' if devices <= 2 else 'Family'


def _vault(c, customer_id):
    from .delivery import vault
    return vault(c, customer_id)


def dashboard(c, customer):
    from .payments import automatic_enabled
    ts = parse_expiry(customer['expires'])
    trial = c.execute('SELECT kind,status,expires FROM trials WHERE customer_id=?', (customer['id'],)).fetchone()
    if customer['ever_client']:
        status = 'vencido' if ts and ts < time.time() else 'ativo' if ts else 'a_confirmar'
    else:
        status = 'teste' if trial else 'sem_plano'
    orders = c.execute('SELECT o.id,o.amount,o.status,o.created,o.purpose,coalesce(p.tier,a.name,p.service) AS service,p.days,p.devices FROM orders o LEFT JOIN plans p ON p.id=o.plan_id LEFT JOIN apps a ON a.id=o.app_id WHERE o.customer_id=? AND coalesce(o.archived,0)=0 ORDER BY o.id DESC LIMIT 20', (customer['id'],)).fetchall()
    tickets = c.execute('SELECT id,category,subject,summary,status,created,origin FROM tickets WHERE customer_id=? ORDER BY id DESC LIMIT 20', (customer['id'],)).fetchall()
    out_tickets = []
    for t in tickets:
        msgs = c.execute('SELECT direction,text,created FROM support_messages WHERE ticket_id=? ORDER BY id', (t['id'],)).fetchall()
        out_tickets.append({**dict(t), 'messages': [dict(m) for m in msgs]})
    renew = []
    if customer['ever_client']:
        tier = tier_of(customer)
        renew = [dict(p) for p in c.execute('SELECT id,tier,devices,days,price FROM plans WHERE active=1 AND price>0 AND tier=? AND devices=? ORDER BY days', (tier, customer['devices'] or 1))]
    return {
        'customer': {'name': customer['name'], 'phone': customer['phone'] or customer['contact_phone'] or '', 'plan': customer['plan'] or '',
                     'devices': customer['devices'], 'expires': customer['expires'] or '', 'expires_ts': ts, 'status': status,
                     'trial': dict(trial) if trial else None, 'email': customer['email'] or '', 'has_password': has_password(c, customer['id'])},
        'orders': [{**dict(o), 'status_label': STATUSES.get(o['status'], o['status'])} for o in orders],
        'deliveries': _vault(c, customer['id']),
        'tickets': out_tickets,
        'renew_plans': renew,
        'payment_mode': 'auto' if automatic_enabled(c) else ('manual' if setting(c, 'pix_key') and setting(c, 'pix_name') else 'off'),
        'support_group_url': setting(c, 'support_group_url') if customer['ever_client'] else '',
        'now': time.time(),
    }


def order_channel(c, customer):
    """Pedidos do portal avisam o pagamento na conversa do bot, quando houver."""
    channel, peer = delivery_target(c, customer)
    return (channel, peer) if channel else ('cliente', str(customer['id']))


def renew(c, customer, plan_id):
    from .payments import automatic_enabled, charge_for_order, expiration_minutes
    from .notifications import notify
    if not customer['ever_client']:
        raise ClientError(400, 'Não encontramos uma assinatura para renovar. Contrate um plano pelo bot.')
    plan = c.execute('SELECT * FROM plans WHERE id=? AND active=1 AND price>0 AND tier=? AND devices=?', (plan_id, tier_of(customer), customer['devices'] or 1)).fetchone()
    if not plan:
        raise ClientError(400, 'Escolha um período disponível para o seu plano.')
    channel, peer = order_channel(c, customer)
    order = c.execute("SELECT * FROM orders WHERE customer_id=? AND plan_id=? AND purpose='renewal' AND status='awaiting_payment' AND amount=? AND created>? ORDER BY id DESC LIMIT 1",
                      (customer['id'], plan['id'], plan['price'], time.time() - 3600)).fetchone()
    if not order:
        oid = c.execute('INSERT INTO orders(customer_id,channel,peer,plan_id,purpose,amount,created) VALUES(?,?,?,?,?,?,?)',
                        (customer['id'], channel, peer, plan['id'], 'renewal', plan['price'], time.time())).lastrowid
        order = c.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
        audit(c, 'cliente', 'client_renew_order', oid)
    result = {'order': order['id'], 'amount': order['amount'], 'plan': f'{plan["tier"]} · {plan["devices"]} dispositivo(s) · {plan["days"]} dias'}
    if automatic_enabled(c):
        try:
            charge = charge_for_order(c, order, customer, f'Shelby Systems pedido {order["id"]}')
            return {**result, 'mode': 'auto', 'copy_paste': charge['copy_paste'], 'qr_base64': charge['qr_base64'],
                    'expires': charge['expires'], 'minutes': expiration_minutes(c)}
        except Exception as exc:
            notify(c, f'Falha ao gerar Pix automático · pedido #{order["id"]}', f'{str(exc)[:200]}\nOrigem: Área do Cliente. O cliente recebeu a chave Pix manual, se configurada.')
    if setting(c, 'pix_key') and setting(c, 'pix_name'):
        return {**result, 'mode': 'manual', 'pix_key': setting(c, 'pix_key'), 'pix_name': setting(c, 'pix_name'),
                'pix_bank': setting(c, 'pix_bank') or 'Confira no aplicativo do banco'}
    raise ClientError(503, 'O pagamento está sendo configurado. Abra um chamado em Suporte.')


def create_ticket(c, customer, subject, text):
    from .notifications import notify
    subject, text = str(subject or '').strip()[:120], str(text or '').strip()[:4000]
    if len(subject) < 3 or len(text) < 5:
        raise ClientError(400, 'Informe um assunto e descreva o que precisa.')
    if c.execute("SELECT count(*) FROM tickets WHERE customer_id=? AND origin='cliente' AND created>?", (customer['id'], time.time() - 3600)).fetchone()[0] >= 5:
        raise ClientError(429, 'Muitos chamados abertos na última hora. Aguarde o retorno da equipe.')
    tid = c.execute("INSERT INTO tickets(customer_id,channel,peer,category,summary,status,created,origin,subject) VALUES(?,?,?,?,?,'open',?,'cliente',?)",
                    (customer['id'], 'cliente', str(customer['id']), 'Área do Cliente', f'{subject}\n{text}', time.time(), subject)).lastrowid
    c.execute("INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,'incoming',?,?)", (tid, text, time.time()))
    notify(c, f'Novo chamado na Área do Cliente #{tid}', f'Cliente: {customer["name"]} · {customer["phone"] or customer["contact_phone"] or "sem telefone"}\nAssunto: {subject}\n{text[:500]}\nResponda em Painel › Área do Cliente.')
    return tid


def add_message(c, customer, ticket_id, text):
    text = str(text or '').strip()[:4000]
    if not text:
        raise ClientError(400, 'Escreva sua mensagem.')
    t = c.execute('SELECT * FROM tickets WHERE id=? AND customer_id=?', (ticket_id, customer['id'])).fetchone()
    if not t:
        raise ClientError(404, 'Chamado não encontrado.')
    if t['status'] != 'open':
        raise ClientError(409, 'Este chamado foi encerrado. Abra um novo chamado.')
    c.execute("INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,'incoming',?,?)", (ticket_id, text, time.time()))
    return True


# ------------------------------------------------------------------ rotas

def register(app, require_admin, templates):
    from fastapi import Depends, HTTPException, Request, UploadFile
    from fastapi.responses import HTMLResponse, JSONResponse
    from .db import db

    def client_ip(request):
        return (request.client.host if request.client else '')[:64]

    def guard(c):
        if not enabled(c):
            raise HTTPException(404, 'Área do Cliente desativada')

    def require_client(request: Request):
        with db() as c:
            guard(c)
            customer = session_customer(c, request.cookies.get(COOKIE, ''))
        if not customer:
            raise HTTPException(401, 'Entre com seu e-mail e senha para continuar.')
        return dict(customer)

    def run(fn, *args):
        try:
            with db() as c:
                return fn(c, *args)
        except ClientError as exc:
            raise HTTPException(exc.status, exc.detail)

    @app.get('/cliente', response_class=HTMLResponse)
    def cliente_page(request: Request):
        with db() as c:
            on = enabled(c)
        return templates.TemplateResponse(request=request, name='cliente.html', context={'enabled': on}, status_code=200 if on else 404)

    @app.post('/api/cliente/otp')
    def cliente_otp(body: dict, request: Request):
        with db() as c:
            guard(c)
        return run(request_otp, body.get('phone'), client_ip(request))

    @app.post('/api/cliente/verify')
    def cliente_verify(body: dict, request: Request):
        with db() as c:
            guard(c)
        token, customer, days = run(verify_otp, body.get('phone'), body.get('code'), client_ip(request), body.get('remember', True))
        with db() as c:
            pwd = has_password(c, customer['id'])
        response = JSONResponse({'ok': True, 'name': customer['name'], 'email': customer['email'] or '', 'has_password': pwd})
        response.set_cookie(COOKIE, token, max_age=days * 86400, httponly=True, secure=COOKIE_SECURE, samesite='lax', path='/')
        return response

    @app.post('/api/cliente/login')
    def cliente_login(body: dict, request: Request):
        with db() as c:
            guard(c)
        token, customer, days = run(login_email, body.get('email'), body.get('password'), body.get('remember', True), client_ip(request))
        response = JSONResponse({'ok': True, 'name': customer['name'], 'email': customer['email'] or '', 'has_password': True})
        response.set_cookie(COOKIE, token, max_age=days * 86400, httponly=True, secure=COOKIE_SECURE, samesite='lax', path='/')
        return response

    @app.post('/api/cliente/password-reset/request')
    def cliente_reset_request(body: dict, request: Request):
        with db() as c:
            guard(c)
        result = run(request_password_reset, body.get('email'), client_ip(request))
        try:
            from .email_smtp import process_outbox
            process_outbox(5)
        except Exception:
            pass
        return result

    @app.post('/api/cliente/password-reset/confirm')
    def cliente_reset_confirm(body: dict, request: Request):
        with db() as c:
            guard(c)
        result = run(confirm_password_reset, body.get('token'), body.get('password'), body.get('confirm_password'))
        customer = result.pop('_customer', None)
        response = JSONResponse(result)
        if customer:
            with db() as c:
                token, days = create_session(c, customer, client_ip(request), True)
            response.set_cookie(COOKIE, token, max_age=days * 86400, httponly=True,
                                secure=COOKIE_SECURE, samesite='lax', path='/')
        return response

    @app.post('/api/cliente/password')
    def cliente_set_password(body: dict, customer=Depends(require_client)):
        return run(lambda c: set_password(
            c, c.execute('SELECT * FROM customers WHERE id=?', (customer['id'],)).fetchone(),
            body.get('email'), body.get('password'), body.get('confirm_password')))

    @app.post('/api/cliente/logout')
    def cliente_logout(request: Request):
        token = request.cookies.get(COOKIE, '')
        if token:
            with db() as c:
                c.execute('DELETE FROM client_sessions WHERE token=?', (token_hash(token),))
        response = JSONResponse({'ok': True})
        response.delete_cookie(COOKIE, path='/')
        return response

    @app.get('/api/cliente/me')
    def cliente_me(customer=Depends(require_client)):
        with db() as c:
            return dashboard(c, c.execute('SELECT * FROM customers WHERE id=?', (customer['id'],)).fetchone())

    @app.post('/api/cliente/renew')
    def cliente_renew(body: dict, customer=Depends(require_client)):
        try:
            plan_id = int(body.get('plan_id'))
        except (TypeError, ValueError):
            raise HTTPException(400, 'Plano inválido')
        return run(lambda c: renew(c, c.execute('SELECT * FROM customers WHERE id=?', (customer['id'],)).fetchone(), plan_id))

    @app.get('/api/cliente/orders/{order_id}/status')
    def cliente_order_status(order_id: int, customer=Depends(require_client)):
        from .payments import check_charge
        with db() as c:
            order = c.execute('SELECT id,status FROM orders WHERE id=? AND customer_id=?', (order_id, customer['id'])).fetchone()
            if not order:
                raise HTTPException(404, 'Pedido não encontrado')
            charge = c.execute("SELECT id,last_check FROM pix_charges WHERE order_id=? AND status='pending' ORDER BY id DESC LIMIT 1", (order_id,)).fetchone()
        if order['status'] == 'awaiting_payment' and charge and time.time() - (charge['last_check'] or 0) > 15:
            check_charge(charge['id'])
        with db() as c:
            order = c.execute('SELECT id,status FROM orders WHERE id=?', (order_id,)).fetchone()
        return {'id': order['id'], 'status': order['status'], 'status_label': STATUSES.get(order['status'], order['status']),
                'paid': order['status'] in ('paid', 'fulfilled')}

    @app.post('/api/cliente/orders/{order_id}/proof')
    async def cliente_proof(order_id: int, file: UploadFile, customer=Depends(require_client)):
        from .notifications import notify
        raw = await file.read(5 * 1024 * 1024 + 1)
        if len(raw) > 5 * 1024 * 1024:
            raise HTTPException(413, 'Máximo de 5 MB')
        ext = 'pdf' if raw.startswith(b'%PDF-') else 'png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'jpg' if raw.startswith(b'\xff\xd8\xff') else 'webp' if raw.startswith(b'RIFF') and raw[8:12] == b'WEBP' else None
        if not ext:
            raise HTTPException(400, 'Envie imagem (JPG, PNG, WEBP) ou PDF')
        with db() as c:
            order = c.execute("SELECT * FROM orders WHERE id=? AND customer_id=? AND status IN ('awaiting_payment','review')", (order_id, customer['id'])).fetchone()
            if not order:
                raise HTTPException(404, 'Pedido não encontrado')
            path = DATA / 'proofs'
            path.mkdir(exist_ok=True)
            filename = secrets.token_hex(16) + '.' + ext
            (path / filename).write_bytes(raw)
            c.execute("UPDATE orders SET proof=?,status='review' WHERE id=?", (filename, order_id))
            if order['status'] != 'review':
                notify(c, f'Comprovante recebido · pedido #{order_id}', f'{customer["name"]}\nOrigem: Área do Cliente\nValor: R$ {order["amount"] / 100:.2f}\nConfira o comprovante em Pedidos.')
        return {'ok': True}

    @app.post('/api/cliente/tickets')
    def cliente_ticket(body: dict, customer=Depends(require_client)):
        return {'ok': True, 'id': run(lambda c: create_ticket(c, customer, body.get('subject'), body.get('text')))}

    @app.post('/api/cliente/tickets/{ticket_id}/messages')
    def cliente_ticket_message(ticket_id: int, body: dict, customer=Depends(require_client)):
        run(lambda c: add_message(c, customer, ticket_id, body.get('text')))
        return {'ok': True}

    # ---- administração (respostas e encerramento usam /api/tickets/{id}/action)
    @app.get('/api/client-area/tickets')
    def admin_client_tickets(s=Depends(require_admin)):
        with db() as c:
            rows = c.execute("SELECT t.*,cu.name,cu.phone FROM tickets t LEFT JOIN customers cu ON cu.id=t.customer_id WHERE t.origin='cliente' ORDER BY t.status='open' DESC, t.id DESC LIMIT 200").fetchall()
            out = []
            for t in rows:
                msgs = c.execute('SELECT direction,text,created FROM support_messages WHERE ticket_id=? ORDER BY id', (t['id'],)).fetchall()
                out.append({**dict(t), 'messages': [dict(m) for m in msgs]})
            return {'tickets': out, 'enabled': enabled(c)}

    @app.put('/api/client-area/settings')
    def admin_client_settings(body: dict, s=Depends(require_admin)):
        value = body.get('client_area_enabled')
        if value not in ('true', 'false'):
            raise HTTPException(400, 'Use true ou false')
        with db() as c:
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', ('client_area_enabled', value))
            audit(c, str(s['admin_id']), 'client_area_' + ('on' if value == 'true' else 'off'), '')
        return {'ok': True}
