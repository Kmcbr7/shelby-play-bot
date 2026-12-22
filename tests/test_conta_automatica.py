"""Conta automática pós-compra: sem cadastro público, acesso por e-mail."""
import re

from fastapi.testclient import TestClient

from app import client_area
from app.db import db
from app.main import app
from app.orders import apply_action
from app.security import encrypt, hash_password

ORIGIN = {'Origin': 'http://testserver'}


def admin(client):
    with db() as c:
        c.execute('INSERT INTO admins(email,password) VALUES(?,?)',
                  ('owner@example.com', hash_password('password-long-enough')))
    client.post('/auth/login', headers=ORIGIN,
                json={'email': 'owner@example.com', 'password': 'password-long-enough'})
    return {'Origin': 'http://testserver',
            'X-CSRF-Token': client.get('/api/session').json()['csrf']}


def enable_email():
    with db() as c:
        for key, value in {
            'client_area_enabled': 'true',
            'smtp_enabled': 'true', 'email_method': 'brevo',
            'brevo_from_email': 'contato@example.com',
            'brevo_api_key': encrypt('chave-teste'),
            'email_recovery_enabled': 'true', 'email_receipt_enabled': 'true',
            'pix_key': 'pix@shelby.example', 'pix_name': 'Shelby Systems',
            'pix_bank': 'Banco Teste',
        }.items():
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, value))


def test_public_checkout_only_creates_account_after_master_release(monkeypatch):
    enable_email()
    monkeypatch.setattr(client_area, 'BASE_URL', 'https://testserver')
    monkeypatch.setattr('app.email_smtp.process_outbox', lambda limit=10: 0)
    with TestClient(app) as client:
        h = admin(client)
        plan = client.get('/api/cliente/planos-robos').json()['plans'][0]

        bad = client.post('/api/cliente/assinar', headers=ORIGIN, json={
            'plan_id': plan['id'], 'name': 'Ana Souza',
            'email': 'invalido', 'phone': '62 99999-0001'})
        assert bad.status_code == 400

        checkout = client.post('/api/cliente/assinar', headers=ORIGIN, json={
            'plan_id': plan['id'], 'name': 'Ana Souza',
            'email': 'ANA@example.com', 'phone': '62 99999-0001'})
        assert checkout.status_code == 200, checkout.text
        body = checkout.json()
        assert body['manual_pix']['pix_key'] == 'pix@shelby.example'
        assert 'conta é criada automaticamente' in body['message']

        with db() as c:
            # Pedido pendente não é conta: nenhum cliente/credencial nasceu ainda.
            assert c.execute('SELECT count(*) FROM customers').fetchone()[0] == 0
            req = c.execute('SELECT * FROM robot_requests WHERE id=?',
                            (body['request'],)).fetchone()
            assert req['customer_id'] is None
            assert req['buyer_email'] == 'ana@example.com'
            assert req['buyer_phone'] == '5562999990001'

        again = client.post('/api/cliente/assinar', headers=ORIGIN, json={
            'plan_id': plan['id'], 'name': 'Ana Souza',
            'email': 'ana@example.com', 'phone': '62 99999-0001'})
        assert again.json()['already'] is True
        assert again.json()['request'] == body['request']

        pending = client.get('/api/robot-plans', headers=h).json()['requests'][0]
        assert pending['customer_name'] == 'Ana Souza'
        assert pending['email'] == 'ana@example.com'
        assert pending['source'] == 'public_checkout'

        decided = client.post(
            f"/api/robot-requests/{body['request']}/decide", headers=h,
            json={'approve': True, 'days': 30})
        assert decided.status_code == 200, decided.text
        result = decided.json()
        assert result['account_created'] is True
        assert result['account_email_queued'] is True
        assert result['subscription']['status'] == 'active'

        with db() as c:
            customer = c.execute('SELECT * FROM customers').fetchone()
            assert customer['email'] == 'ana@example.com'
            assert customer['ever_client'] == 1
            mail = c.execute(
                "SELECT * FROM email_outbox WHERE kind='client_account_welcome'").fetchone()
            assert mail['recipient'] == 'ana@example.com'
            assert 'conta' in mail['body_text'] and '24 horas' in mail['body_text']
        token = re.search(r'reset=([A-Za-z0-9_-]+)', mail['body_text']).group(1)

        # Tela aprovada: define a senha e já entra na Área do Cliente.
        client.cookies.clear()
        defined = client.post('/api/cliente/password-reset/confirm', headers=ORIGIN, json={
            'token': token, 'password': 'senha-forte-1',
            'confirm_password': 'senha-forte-1'})
        assert defined.status_code == 200, defined.text
        assert client.get('/api/cliente/me').status_code == 200
        client.post('/api/cliente/logout', headers=ORIGIN)
        login = client.post('/api/cliente/login', headers=ORIGIN, json={
            'email': 'ana@example.com', 'password': 'senha-forte-1'})
        assert login.status_code == 200

        # Decidir de novo não duplica conta/e-mail.
        client.cookies.clear()
        client.post('/auth/login', headers=ORIGIN,
                    json={'email': 'owner@example.com', 'password': 'password-long-enough'})
        h = {'Origin': 'http://testserver',
             'X-CSRF-Token': client.get('/api/session').json()['csrf']}
        assert client.post(f"/api/robot-requests/{body['request']}/decide",
                           headers=h, json={'approve': True}).status_code == 404
        with db() as c:
            assert c.execute('SELECT count(*) FROM customers').fetchone()[0] == 1
            assert c.execute(
                "SELECT count(*) FROM email_outbox WHERE kind='client_account_welcome'"
            ).fetchone()[0] == 1


def test_checkout_conflict_blocks_release_without_mixing_accounts(monkeypatch):
    enable_email()
    monkeypatch.setattr(client_area, 'BASE_URL', 'https://testserver')
    monkeypatch.setattr('app.email_smtp.process_outbox', lambda limit=10: 0)
    with db() as c:
        c.execute("INSERT INTO customers(phone,name,email,contact_phone,ever_client) "
                  "VALUES('5562999990001','Ana','ana@example.com','5562999990001',1)")
        c.execute("INSERT INTO customers(phone,name,email,contact_phone,ever_client) "
                  "VALUES('5562999990002','Bia','bia@example.com','5562999990002',1)")
    with TestClient(app) as client:
        h = admin(client)
        plan = client.get('/api/cliente/planos-robos').json()['plans'][0]
        checkout = client.post('/api/cliente/assinar', headers=ORIGIN, json={
            'plan_id': plan['id'], 'name': 'Ana Souza',
            'email': 'ana@example.com', 'phone': '62 99999-0002'}).json()
        decided = client.post(
            f"/api/robot-requests/{checkout['request']}/decide", headers=h,
            json={'approve': True, 'days': 30})
        assert decided.status_code == 409
        with db() as c:
            req = c.execute('SELECT status,customer_id FROM robot_requests WHERE id=?',
                            (checkout['request'],)).fetchone()
            assert req['status'] == 'pending' and req['customer_id'] is None
            assert c.execute('SELECT count(*) FROM robot_subscriptions').fetchone()[0] == 0


def test_paid_generic_order_queues_account_access(monkeypatch):
    enable_email()
    monkeypatch.setattr(client_area, 'BASE_URL', 'https://testserver')
    with db() as c:
        cid = c.execute(
            "INSERT INTO customers(phone,name,email,contact_phone,ever_client) "
            "VALUES('5562999990003','Caio','caio@example.com','5562999990003',0)").lastrowid
        oid = c.execute(
            "INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,created) "
            "VALUES(?,'whatsapp','5562999990003@c.us','plan',3500,'review',0)",
            (cid,)).lastrowid
        apply_action(c, oid, 'paid', 'master')
        customer = c.execute('SELECT ever_client FROM customers WHERE id=?', (cid,)).fetchone()
        mail = c.execute(
            "SELECT recipient,body_text FROM email_outbox "
            "WHERE kind='client_account_welcome'").fetchone()
    assert customer['ever_client'] == 0  # vira cliente na entrega, como já era
    assert mail['recipient'] == 'caio@example.com'
    assert 'reset=' in mail['body_text']


def test_checkout_frontend_markers_no_public_signup():
    enable_email()
    with TestClient(app) as client:
        page = client.get('/cliente').text
        js = client.get('/static/cliente/cliente.js').text
    assert 'cliente.js?v=2.9.0' in page and 'cliente.css?v=2.9.0' in page
    assert '© 2026–2027 Shelby Systems. Todos os direitos reservados.' in page
    for marker in ('Seus dados para o acesso', 'Nome completo', 'E-mail',
                   'Telefone / WhatsApp com DDD', 'Continuar para o Pix',
                   'Conta criada automaticamente', 'E-mail de acesso enviado',
                   'Defina sua senha', 'Entrar na Área do cliente'):
        assert marker in js
    assert 'Criar conta' not in js
