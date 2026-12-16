import time

from fastapi.testclient import TestClient

from app import email_smtp
from app.db import db
from app.main import app
from app.orders import apply_action
from app.segmentation import record_interest, tags_for
from app.security import decrypt, verify_password
from test_panel_v2 import admin

CONFIG = {'smtp_enabled': True, 'smtp_host': 'smtp.exemplo.com', 'smtp_port': 587,
          'smtp_security': 'starttls', 'smtp_username': 'loja@exemplo.com',
          'smtp_password': 'senha-smtp-secreta', 'smtp_from_email': 'loja@exemplo.com',
          'smtp_from_name': 'Shelby Systems', 'email_receipt_enabled': True,
          'email_recovery_enabled': True}


def test_email_config_never_returns_password_and_empty_preserves():
    with admin() as client:
        assert client.put('/api/email/config', json=CONFIG).status_code == 200
        got = client.get('/api/email/config')
        assert got.status_code == 200 and got.json()['password_configured'] is True
        assert 'senha-smtp-secreta' not in got.text and 'smtp_password' not in got.json()
        again = dict(CONFIG, smtp_password='', smtp_from_name='Shelby')
        assert client.put('/api/email/config', json=again).status_code == 200
        with db() as c:
            stored = c.execute("SELECT value FROM settings WHERE key='smtp_password'").fetchone()[0]
        assert stored != 'senha-smtp-secreta' and decrypt(stored) == 'senha-smtp-secreta'


def test_email_test_uses_mock_and_friendly_error(monkeypatch):
    sent = []
    monkeypatch.setattr(email_smtp, 'send_email',
                        lambda cfg, to, subject, text, html='': sent.append((to, subject)))
    with admin() as client:
        client.put('/api/email/config', json=CONFIG)
        r = client.post('/api/email/test', json={'recipient': ''})
        assert r.status_code == 200 and sent and sent[0][0] == 'ui@example.com'
        monkeypatch.setattr(email_smtp, 'send_email',
                            lambda *a, **k: (_ for _ in ()).throw(email_smtp.smtplib.SMTPAuthenticationError(535, b'no')))
        r = client.post('/api/email/test', json={'recipient': 'x@exemplo.com'})
        assert r.status_code == 400 and 'Usuário ou senha' in r.json()['detail']


def _paid_order():
    with db() as c:
        cid = c.execute("INSERT INTO customers(phone,name,email) VALUES('5511999999999','Ana','ana@exemplo.com')").lastrowid
        oid = c.execute("INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,created) "
                        "VALUES(?,'whatsapp','5511999999999','purchase',3500,'awaiting_payment',?)",
                        (cid, time.time())).lastrowid
    return cid, oid


def test_receipt_enqueued_once_and_sent_by_outbox(monkeypatch):
    with admin() as client:
        client.put('/api/email/config', json=CONFIG)
    cid, oid = _paid_order()
    with db() as c:
        apply_action(c, oid, 'paid', 'teste')
        assert email_smtp.enqueue_receipt(c, oid) is False  # reprocessar não duplica
        rows = c.execute('SELECT * FROM email_outbox').fetchall()
        assert len(rows) == 1 and rows[0]['recipient'] == 'ana@exemplo.com'
        assert 'Pedido' in rows[0]['body_text'] and 'R$ 35,00' in rows[0]['body_text']
    sent = []
    monkeypatch.setattr(email_smtp, 'send_email', lambda cfg, to, s, t, h='': sent.append(to))
    assert email_smtp.process_outbox() == 1 and sent == ['ana@exemplo.com']
    assert email_smtp.process_outbox() == 0


def test_password_reset_generic_single_use_and_kills_sessions(monkeypatch):
    sent = []
    monkeypatch.setattr(email_smtp, 'send_email',
                        lambda cfg, to, subject, text, html='': sent.append(text))
    monkeypatch.setattr(email_smtp, 'BASE_URL', 'https://shelby.exemplo.com')
    with admin() as client:
        client.put('/api/email/config', json=CONFIG)
        headers = {'Origin': 'http://testserver'}
        with TestClient(app) as public:
            unknown = public.post('/auth/password-reset/request', headers=headers,
                                  json={'email': 'ninguem@exemplo.com'})
            known = public.post('/auth/password-reset/request', headers=headers,
                                json={'email': 'ui@example.com'})
            assert unknown.json() == known.json() and unknown.status_code == known.status_code == 200
            assert len(sent) == 1
            token = sent[0].split('token=')[1].split()[0]
            body = {'token': token, 'new_password': 'nova-senha-segura-123',
                    'confirm_password': 'nova-senha-segura-123'}
            assert public.post('/auth/password-reset/confirm', headers=headers, json=body).status_code == 200
            assert public.post('/auth/password-reset/confirm', headers=headers, json=body).status_code == 400
        assert client.get('/api/profile').status_code == 401  # sessões derrubadas
    with db() as c:
        stored = c.execute('SELECT password FROM admins').fetchone()[0]
    assert verify_password('nova-senha-segura-123', stored)


def test_segmentation_tags_and_campaign_filter():
    with db() as c:
        cid = c.execute("INSERT INTO customers(phone,name,email,ever_client,expires) "
                        "VALUES('5511888888888','Bia','bia@exemplo.com',1,'31/12/2099')").lastrowid
        record_interest(c, cid, 'interesse:produto:scripts')
        c.execute("INSERT INTO marketing_consents VALUES(?,'whatsapp','opted_in','teste',?)", (cid, time.time()))
        customer = c.execute('SELECT * FROM customers WHERE id=?', (cid,)).fetchone()
        tags = tags_for(c, customer)
    assert {'ativo', 'interesse:produto:scripts', 'aceita-ofertas:whatsapp'} <= set(tags)
    from app.marketing import audience_preview
    with db() as c:
        assert audience_preview(c, 'whatsapp', 'active',
                                {'tags': ['interesse:produto:scripts']})['segment'] == 1
        assert audience_preview(c, 'whatsapp', 'active',
                                {'tags': ['interesse:produto:cursos-ebooks']})['segment'] == 0


def test_gmail_config_normalizes_app_password_and_validates_username():
    gmail = dict(CONFIG, smtp_host='SMTP.GMAIL.COM', smtp_username='Loja@Gmail.com',
                 smtp_password='abcd efgh ijkl mnop', smtp_from_email='loja@gmail.com')
    with admin() as client:
        assert client.put('/api/email/config', json=gmail).status_code == 200
        got = client.get('/api/email/config').json()
        assert got['smtp_host'] == 'smtp.gmail.com'
        assert got['smtp_username'] == 'loja@gmail.com'
        bad = dict(gmail, smtp_username='SHELBY SYSTEMS')
        r = client.put('/api/email/config', json=bad)
        assert r.status_code == 422 and 'não o nome do aplicativo' in r.json()['detail']
        mismatch = dict(gmail, smtp_from_email='outro@gmail.com')
        r = client.put('/api/email/config', json=mismatch)
        assert r.status_code == 422 and 'mesmo e-mail' in r.json()['detail']
    with db() as c:
        stored = c.execute("SELECT value FROM settings WHERE key='smtp_password'").fetchone()[0]
    assert decrypt(stored) == 'abcdefghijklmnop'


def test_smtp_send_gmail_starttls_login_without_spaces(monkeypatch):
    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=0):
            calls.append(('connect', host, port, timeout))

        def ehlo(self):
            calls.append(('ehlo',))

        def starttls(self, context=None):
            calls.append(('starttls', bool(context)))

        def login(self, username, password):
            calls.append(('login', username, password))

        def send_message(self, msg):
            calls.append(('send', msg['To']))

        def quit(self):
            calls.append(('quit',))

    monkeypatch.setattr(email_smtp.smtplib, 'SMTP', FakeSMTP)
    cfg = {'smtp_host': 'smtp.gmail.com', 'smtp_port': 587, 'smtp_security': 'starttls',
           'smtp_username': 'Loja@Gmail.com', 'smtp_password': 'abcd efgh ijkl mnop',
           'smtp_from_email': 'loja@gmail.com', 'smtp_from_name': 'Shelby Systems'}
    email_smtp.send_email(cfg, 'ana@exemplo.com', 'Assunto', 'Texto')
    assert calls == [('connect', 'smtp.gmail.com', 587, 15), ('ehlo',),
                     ('starttls', True), ('ehlo',),
                     ('login', 'loja@gmail.com', 'abcdefghijklmnop'),
                     ('send', 'ana@exemplo.com'), ('quit',)]


def test_friendly_errors_distinguish_causes():
    cfg = {'smtp_host': 'smtp.gmail.com', 'smtp_port': 587}
    assert 'TLS/SSL' in email_smtp.friendly_error(email_smtp.ssl.SSLError('bad'), cfg)
    assert 'DNS' in email_smtp.friendly_error(email_smtp.socket.gaierror('no'), cfg)
    assert '465 com segurança SSL' in email_smtp.friendly_error(TimeoutError(), cfg)
    assert 'recusou a conexão' in email_smtp.friendly_error(ConnectionRefusedError(), cfg)
    auth = email_smtp.friendly_error(
        email_smtp.smtplib.SMTPAuthenticationError(535, b'no'), cfg)
    assert 'não é o nome do aplicativo' in auth
