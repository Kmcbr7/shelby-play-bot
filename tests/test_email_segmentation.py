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

    monkeypatch.setattr(email_smtp, '_SMTP', FakeSMTP)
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


def _fake_dns_and_sockets(monkeypatch, outcomes):
    """DNS devolve IPv6 primeiro; outcomes[ip] é exceção ou None (conecta)."""
    sock = email_smtp.socket
    infos = [
        (sock.AF_INET6, sock.SOCK_STREAM, 6, '', ('2001:db8::1', 587, 0, 0)),
        (sock.AF_INET, sock.SOCK_STREAM, 6, '', ('192.0.2.1', 587)),
    ]
    monkeypatch.setattr(sock, 'getaddrinfo', lambda *a, **k: infos)
    tried = []

    class FakeSocket:
        def __init__(self, family, socktype, proto):
            self.family = family
            self.timeouts = []
            self.closed = False

        def settimeout(self, value):
            self.timeouts.append(value)

        def bind(self, address):
            pass

        def connect(self, sockaddr):
            tried.append(sockaddr[0])
            error = outcomes.get(sockaddr[0])
            if error is not None:
                raise error

        def close(self):
            self.closed = True

    monkeypatch.setattr(sock, 'socket', FakeSocket)
    return tried


def test_connect_prefers_ipv4_when_ipv6_has_no_route(monkeypatch):
    # Cenário do EasyPanel: IPv6 sem rota (errno 101). IPv4 é tentado
    # primeiro e conecta, sem nem depender do IPv6 quebrado.
    tried = _fake_dns_and_sockets(monkeypatch, {
        '2001:db8::1': OSError(email_smtp.errno.ENETUNREACH, 'Network is unreachable'),
        '192.0.2.1': None,
    })
    connected = email_smtp._connect_socket('smtp.gmail.com', 587, timeout=15)
    assert tried == ['192.0.2.1']
    assert connected.family == email_smtp.socket.AF_INET
    assert connected.timeouts[-1] == 15  # timeout cheio restaurado p/ a sessão


def test_connect_falls_back_to_next_address(monkeypatch):
    tried = _fake_dns_and_sockets(monkeypatch, {
        '192.0.2.1': OSError(email_smtp.errno.ENETUNREACH, 'Network is unreachable'),
        '2001:db8::1': None,
    })
    connected = email_smtp._connect_socket('smtp.gmail.com', 587, timeout=15)
    assert tried == ['192.0.2.1', '2001:db8::1']
    assert connected.family == email_smtp.socket.AF_INET6


def test_connect_all_addresses_fail_clear_error(monkeypatch):
    _fake_dns_and_sockets(monkeypatch, {
        '192.0.2.1': OSError(email_smtp.errno.ENETUNREACH, 'Network is unreachable'),
        '2001:db8::1': OSError(email_smtp.errno.ENETUNREACH, 'Network is unreachable'),
    })
    try:
        email_smtp._connect_socket('smtp.gmail.com', 587, timeout=15)
        raise AssertionError('deveria ter falhado')
    except email_smtp.SMTPConnectFailed as exc:
        assert [a[0] for a in exc.attempts] == ['IPv4', 'IPv6']
        message = email_smtp.friendly_error(
            exc, {'smtp_host': 'smtp.gmail.com', 'smtp_port': 587})
        assert 'não tem rota de saída' in message
        assert 'hospedagem precisa liberar' in message
        assert 'Não é a senha' in message


def test_tls_verifies_original_hostname_not_ip(monkeypatch):
    seen = {}

    class FakeContext:
        def wrap_socket(self, raw, server_hostname=None):
            seen['server_hostname'] = server_hostname
            seen['raw'] = raw
            return 'socket-tls'

    # SSL direto (porta 465): wrap com o nome, mesmo conectando num IP.
    raw = object()
    monkeypatch.setattr(email_smtp, '_connect_socket', lambda *a, **k: raw)
    server = object.__new__(email_smtp._SMTP_SSL)
    server._host = 'smtp.gmail.com'
    server.context = FakeContext()
    server.source_address = None
    assert server._get_socket('smtp.gmail.com', 465, 15) == 'socket-tls'
    assert seen == {'server_hostname': 'smtp.gmail.com', 'raw': raw}

    # STARTTLS (porta 587): a biblioteca usa self._host, que continua
    # sendo o nome original, não o IP conectado.
    seen.clear()
    server = object.__new__(email_smtp._SMTP)
    server._host = 'smtp.gmail.com'
    server.sock = raw
    server.file = None
    server.helo_resp = b'ok'
    server.ehlo_resp = b'ok'
    server.esmtp_features = {'starttls': ''}
    server.does_esmtp = True
    server.docmd = lambda *a, **k: (220, b'go ahead')
    server.starttls(context=FakeContext())
    assert seen['server_hostname'] == 'smtp.gmail.com'
    assert server.sock == 'socket-tls'
