import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from contextlib import contextmanager
from fastapi.testclient import TestClient
from app.main import app
from app.flow import handle
from app.db import db, setting
from app.security import hash_password, encrypt
from app import payments, maintenance

TZ = ZoneInfo('America/Sao_Paulo')


def event(c, id, action, text=''):
    return handle(c, dict(channel='whatsapp', peer='5511999999999@c.us', event_id=id, action=action, verified_phone='5511999999999', name='Cliente', text=text, attachment=''))


@contextmanager
def client():
    with db() as c:
        c.execute('INSERT INTO admins(email,password) VALUES("pay@example.com",?)', (hash_password('payment-test-password'),))
    with TestClient(app) as x:
        x.post('/auth/login', headers={'Origin': 'http://testserver'}, json={'email': 'pay@example.com', 'password': 'payment-test-password'})
        x.headers.update({'Origin': 'http://testserver', 'X-CSRF-Token': x.get('/api/session').json()['csrf']})
        yield x


def reset_payments():
    with db() as c:
        c.execute('DELETE FROM pix_charges')
        c.execute("DELETE FROM settings WHERE key IN ('mp_access_token','asaas_api_key','efi_client_id','efi_client_secret','efi_certificate','payment_webhook_secret','backup_last') OR key LIKE 'renewal:%'")
        c.execute("UPDATE settings SET value='manual' WHERE key='payment_provider'")
        c.execute("UPDATE settings SET value='false' WHERE key IN ('renewal_reminders_enabled','backup_telegram_enabled')")


def enable_mp(c):
    c.execute("INSERT OR REPLACE INTO settings VALUES('mp_access_token',?)", (encrypt('APP_USR-test-token'),))
    c.execute("UPDATE settings SET value='mercadopago' WHERE key='payment_provider'")
    c.execute("UPDATE settings SET value='Shelby Systems' WHERE key='pix_name'")


def fake_create(cfg, order_id, amount, description, email, name):
    return {'external_id': f'mp-{order_id}', 'copy_paste': '00020126PIXCOPIAECOLA' + str(amount), 'qr_base64': 'iVBORw0KGgo=', 'ticket_url': '', 'expires': time.time() + 1800}


def go_to_payment(c):
    event(c, '1', 'tier:Start')
    event(c, '2', 'period:30')
    event(c, '3', 'contract')
    event(c, '3a', '', text='Cliente Teste')
    event(c, '3c', '', text='cliente@example.com')
    event(c, '3d', 'profile_confirm')


def test_automatic_pix_flow_and_confirmation(monkeypatch):
    reset_payments()
    monkeypatch.setitem(payments.CREATE, 'mercadopago', fake_create)
    monkeypatch.setitem(payments.STATUS, 'mercadopago', lambda cfg, ch: ('paid', ch['amount']))
    with db() as c:
        enable_mp(c)
        go_to_payment(c)
        charge = c.execute('SELECT * FROM pix_charges').fetchone()
        assert charge and charge['status'] == 'pending'
        texts = [json.loads(r['payload'])['text'] for r in c.execute('SELECT payload FROM outbox ORDER BY id')]
        assert any('Confirmação automática' in t for t in texts)
        assert any(t.startswith('00020126PIXCOPIAECOLA') for t in texts)
        assert not any('Chave Pix:' in t for t in texts)
        event(c, '4', 'payment')  # repetir não cria nova cobrança
        assert c.execute('SELECT COUNT(*) FROM pix_charges').fetchone()[0] == 1
    assert payments.check_charge(charge['id']) == 'paid'
    with db() as c:
        assert c.execute('SELECT status FROM orders').fetchone()[0] == 'paid'
        assert c.execute('SELECT ever_client FROM customers').fetchone()[0] == 0
        assert any('confirmado automaticamente' in json.loads(r['payload'])['text'] for r in c.execute('SELECT payload FROM outbox'))
    assert payments.check_charge(charge['id']) == 'paid'  # idempotente


def test_underpaid_goes_to_review(monkeypatch):
    reset_payments()
    monkeypatch.setitem(payments.CREATE, 'mercadopago', fake_create)
    monkeypatch.setitem(payments.STATUS, 'mercadopago', lambda cfg, ch: ('paid', 100))
    with db() as c:
        enable_mp(c)
        go_to_payment(c)
        charge_id = c.execute('SELECT id FROM pix_charges').fetchone()[0]
    payments.check_charge(charge_id)
    with db() as c:
        assert c.execute('SELECT status FROM orders').fetchone()[0] == 'review'


def test_provider_failure_falls_back_to_manual_key(monkeypatch):
    reset_payments()
    def boom(*a):
        raise payments.PaymentError('HTTP 401')
    monkeypatch.setitem(payments.CREATE, 'mercadopago', boom)
    with db() as c:
        enable_mp(c)
        c.execute("UPDATE settings SET value='chave-manual' WHERE key='pix_key'")
        go_to_payment(c)
        texts = [json.loads(r['payload'])['text'] for r in c.execute('SELECT payload FROM outbox')]
        assert any('Chave Pix: chave-manual' in t for t in texts)
        c.execute("UPDATE settings SET value='' WHERE key='pix_key'")


def test_config_webhook_and_public_page(monkeypatch):
    reset_payments()
    with client() as x:
        r = x.put('/api/payments/config', json={'payment_provider': 'asaas'})
        assert r.status_code == 400
        assert x.put('/api/payments/config', json={'payment_provider': 'mercadopago', 'mp_access_token': 'APP_USR-123'}).status_code == 200
        cfg = x.get('/api/payments/config').json()
        assert cfg['automatic'] is True and cfg['secrets']['mp_access_token'] is True
        assert 'APP_USR-123' not in json.dumps(cfg)
        assert x.put('/api/payments/config', json={'pix_expiration_minutes': '5'}).status_code == 400
        with db() as c:
            secret = setting(c, 'payment_webhook_secret')
            cid = c.execute('INSERT INTO customers(name,phone) VALUES("A","1")').lastrowid
            oid = c.execute('INSERT INTO orders(customer_id,channel,peer,amount,created) VALUES(?,"whatsapp","p",3500,?)', (cid, time.time())).lastrowid
            c.execute('INSERT INTO pix_charges(order_id,provider,external_id,amount,copy_paste,qr_base64,public_token,created,expires) VALUES(?,"mercadopago","999",3500,"PIXCODE","iVBOR","tok123",?,?)', (oid, time.time(), time.time() + 900))
        calls = []
        monkeypatch.setitem(payments.STATUS, 'mercadopago', lambda cfg, ch: calls.append(ch['external_id']) or ('pending', 0))
        assert x.post('/api/payments/webhook/mercadopago/wrong', json={}).status_code == 404
        assert x.post(f'/api/payments/webhook/mercadopago/{secret}', json={'data': {'id': '999'}}).status_code == 200
        assert calls == ['999']
        page = x.get('/pix/tok123')
        assert page.status_code == 200 and 'PIXCODE' in page.text and 'R$ 35,00' in page.text
        assert x.get('/pix/naoexiste').status_code == 404


def test_renewal_reminders_once_per_stage():
    reset_payments()
    now = datetime(2026, 10, 20, 10, 0, tzinfo=TZ).timestamp()
    with db() as c:
        cid = c.execute('INSERT INTO customers(name,phone,ever_client,expires) VALUES("Maria Souza","5511",1,"2026-10-22T09:00:00")').lastrowid
        c.execute('INSERT INTO identities VALUES("whatsapp","5511@c.us",?)', (cid,))
        c.execute('INSERT INTO customers(name,phone,ever_client,expires) VALUES("Longe","5512",1,"2026-12-30T09:00:00")')
    assert maintenance.send_renewal_reminders(now) == 0  # desligado por padrão
    with db() as c:
        c.execute("UPDATE settings SET value='true' WHERE key='renewal_reminders_enabled'")
    assert maintenance.send_renewal_reminders(now) == 1
    assert maintenance.send_renewal_reminders(now) == 0
    night = datetime(2026, 10, 21, 23, 0, tzinfo=TZ).timestamp()
    assert maintenance.send_renewal_reminders(night) == 0
    with db() as c:
        payload = json.loads(c.execute('SELECT payload FROM outbox').fetchone()['payload'])
    assert 'Maria' in payload['text'] and 'vence em 3 dias' in payload['text'] and payload['options'][0][0] == 'renew_current'
    assert maintenance.stage_for(-3 * 86400) is None and maintenance.stage_for(3600) == 'd1' and maintenance.stage_for(-60) == 'd0'


def test_backup_rotation_and_endpoints():
    reset_payments()
    for _ in range(9):
        maintenance.make_backup()
        time.sleep(1.01) if False else None
    assert len(maintenance.list_backups()) <= maintenance.KEEP_BACKUPS
    with client() as x:
        r = x.post('/api/maintenance/backup').json()
        assert r['ok'] and r['delivery'] == 'skipped'
        status = x.get('/api/maintenance/status').json()
        assert status['backup_last']['file'] == r['file']
        assert x.get('/api/maintenance/backup/' + r['file']).status_code == 200
        assert x.get('/api/maintenance/backup/../shelby.db').status_code == 404
        assert x.put('/api/maintenance/config', json={'renewal_reminders_enabled': True}).status_code == 200
        assert x.get('/api/maintenance/status').json()['renewal_reminders_enabled'] is True


class Resp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data


def base_cfg():
    return {'mp_access_token': 'tok', 'minutes': 30, 'webhook_mp': 'https://x/api/payments/webhook/mercadopago/s', 'asaas_api_key': 'k', 'asaas_sandbox': True,
            'asaas_pix_key': 'chave@x.com', 'efi_sandbox': True, 'efi_pix_key': 'chave-efi', 'efi_client_id': 'id', 'efi_client_secret': 'sec'}


def test_provider_payloads(monkeypatch):
    sent = {}
    def post(url, json=None, headers=None, timeout=None, **kw):
        sent['url'], sent['body'], sent['headers'] = url, json, headers
        if 'mercadopago' in url:
            return Resp(201, {'id': 77, 'point_of_interaction': {'transaction_data': {'qr_code': 'MPCODE', 'qr_code_base64': 'B64', 'ticket_url': 'https://mp/t'}}})
        return Resp(200, {'id': 'QR1', 'payload': 'ASAASCODE', 'encodedImage': 'IMG'})
    monkeypatch.setattr(payments.httpx, 'post', post)
    r = payments.mp_create(base_cfg(), 5, 3500, 'Pedido 5', '', 'Ana Paula')
    assert r['copy_paste'] == 'MPCODE' and sent['body']['transaction_amount'] == 35.0 and sent['body']['payment_method_id'] == 'pix'
    assert sent['body']['date_of_expiration'].endswith('-03:00') and sent['headers']['X-Idempotency-Key'].startswith('shelby-5-')
    r = payments.asaas_create(base_cfg(), 6, 9990, 'Pedido 6', '', '')
    assert r['copy_paste'] == 'ASAASCODE' and 'api-sandbox' in sent['url'] and sent['body']['value'] == 99.9 and sent['body']['allowsMultiplePayments'] is False
    monkeypatch.setattr(payments.httpx, 'get', lambda url, **kw: Resp(200, {'data': [{'pixQrCodeId': 'QR1', 'status': 'RECEIVED', 'value': 99.9}]}))
    assert payments.asaas_status(base_cfg(), {'external_id': 'QR1', 'created': time.time()}) == ('paid', 9990)
    monkeypatch.setattr(payments.httpx, 'get', lambda url, **kw: Resp(200, {'status': 'approved', 'transaction_amount': 35}))
    assert payments.mp_status(base_cfg(), {'external_id': '77'}) == ('paid', 3500)


def test_efi_certificate_and_cob(monkeypatch):
    import base64, datetime as dt, os
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12, NoEncryption
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'efi-test')])
    cert = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1).not_valid_before(dt.datetime(2026, 1, 1)).not_valid_after(dt.datetime(2030, 1, 1)).sign(key, hashes.SHA256())
    cfg = base_cfg()
    cfg['efi_certificate'] = base64.b64encode(pkcs12.serialize_key_and_certificates(b'efi', key, cert, None, NoEncryption())).decode()
    seen = {}
    class FakeClient:
        def __init__(self, base_url, cert, timeout):
            seen['base'] = base_url
            seen['pem'] = open(cert).read()
            seen['path'] = cert
            self.headers = {}
        def post(self, path, json=None, auth=None):
            assert path == '/oauth/token' and auth == ('id', 'sec')
            return Resp(200, {'access_token': 'T'})
        def put(self, path, json=None):
            seen['cob'] = (path, json)
            return Resp(201, {'loc': {'id': 9}, 'pixCopiaECola': 'EFICODE'})
        def get(self, path):
            return Resp(200, {'imagemQrcode': 'data:image/png;base64,QRDATA'})
        def close(self):
            pass
    monkeypatch.setattr(payments.httpx, 'Client', FakeClient)
    r = payments.efi_create(cfg, 12, 3500, 'Pedido 12', '', '')
    assert r['copy_paste'] == 'EFICODE' and r['qr_base64'] == 'QRDATA' and 'pix-h.api' in seen['base']
    assert 'PRIVATE KEY' in seen['pem'] and 'CERTIFICATE' in seen['pem'] and not os.path.exists(seen['path'])
    path, body = seen['cob']
    assert path.startswith('/v2/cob/shelby12') and len(path) - len('/v2/cob/') <= 35 and body['valor']['original'] == '35.00' and body['chave'] == 'chave-efi'
    cfg['efi_certificate'] = base64.b64encode(b'invalido').decode()
    import pytest
    with pytest.raises(payments.PaymentError):
        payments.efi_create(cfg, 13, 100, 'x', '', '')
