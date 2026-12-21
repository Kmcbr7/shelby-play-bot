"""Login do cliente: e-mail/senha principal, telefone/código alternativo."""
import json
import re
import time

from fastapi.testclient import TestClient

from app import client_area
from app.db import db
from app.main import app
from app.security import encrypt

ORIGIN = {'Origin': 'http://testserver'}


def setup_customer(email='ana@example.com'):
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES('client_area_enabled','true')")
        cid = c.execute(
            "INSERT INTO customers(name,phone,contact_phone,email,ever_client,plan,devices) "
            "VALUES('Ana Souza','5562999990001','5562999990001',?,1,'Start',1)", (email,)).lastrowid
        c.execute("INSERT INTO identities VALUES('whatsapp','5562999990001@c.us',?)", (cid,))
    return cid


def otp_login(client):
    assert client.post('/api/cliente/otp', headers=ORIGIN,
                       json={'phone': '62999990001'}).status_code == 200
    with db() as c:
        payload = c.execute(
            "SELECT payload FROM outbox WHERE peer='5562999990001@c.us' ORDER BY id DESC LIMIT 1"
        ).fetchone()['payload']
    code = re.search(r'(\d{6})', json.loads(payload)['text']).group(1)
    return client.post('/api/cliente/verify', headers=ORIGIN,
                       json={'phone': '62999990001', 'code': code})


def test_first_access_sets_password_then_email_login():
    cid = setup_customer()
    with TestClient(app) as client:
        r = otp_login(client)
        assert r.status_code == 200 and r.json()['has_password'] is False
        assert client.get('/api/cliente/me').json()['customer']['has_password'] is False
        bad = client.post('/api/cliente/password', headers=ORIGIN, json={
            'email': 'ana@example.com', 'password': 'curta', 'confirm_password': 'curta'})
        assert bad.status_code == 400
        ok = client.post('/api/cliente/password', headers=ORIGIN, json={
            'email': 'ANA@example.com', 'password': 'senha-forte-1',
            'confirm_password': 'senha-forte-1'})
        assert ok.status_code == 200, ok.text
        assert client.get('/api/cliente/me').json()['customer']['has_password'] is True
        client.post('/api/cliente/logout', headers=ORIGIN)
        wrong = client.post('/api/cliente/login', headers=ORIGIN, json={
            'email': 'ana@example.com', 'password': 'errada-123', 'remember': True})
        assert wrong.status_code == 401
        unknown = client.post('/api/cliente/login', headers=ORIGIN, json={
            'email': 'ninguem@example.com', 'password': 'errada-123'})
        assert unknown.status_code == 401 and unknown.json() == wrong.json()
        login = client.post('/api/cliente/login', headers=ORIGIN, json={
            'email': 'ana@example.com', 'password': 'senha-forte-1', 'remember': False})
        assert login.status_code == 200
        assert 'Max-Age=86400' in login.headers['set-cookie']
        assert 'HttpOnly' in login.headers['set-cookie']
        assert client.get('/api/cliente/me').status_code == 200
    with db() as c:
        stored = c.execute('SELECT password_hash FROM client_credentials WHERE customer_id=?',
                           (cid,)).fetchone()['password_hash']
    assert 'senha-forte-1' not in stored and ':' in stored


def test_email_login_lockout():
    setup_customer()
    with db() as c:
        customer = c.execute('SELECT * FROM customers').fetchone()
        client_area.set_password(c, customer, 'ana@example.com', 'senha-forte-1')
    with TestClient(app) as client:
        for _ in range(5):
            r = client.post('/api/cliente/login', headers=ORIGIN, json={
                'email': 'ana@example.com', 'password': 'errada-123'})
            assert r.status_code == 401
        locked = client.post('/api/cliente/login', headers=ORIGIN, json={
            'email': 'ana@example.com', 'password': 'senha-forte-1'})
        assert locked.status_code == 429


def test_password_reset_generic_and_confirm(monkeypatch):
    setup_customer()
    monkeypatch.setattr(client_area, 'BASE_URL', 'https://testserver')
    monkeypatch.setattr('app.email_smtp.process_outbox', lambda limit=10: 0)
    with db() as c:
        for key, value in {
            'smtp_enabled': 'true', 'email_method': 'brevo',
            'brevo_from_email': 'contato@example.com',
            'brevo_api_key': encrypt('chave-teste'),
            'email_recovery_enabled': 'true',
        }.items():
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, value))
    with TestClient(app) as client:
        known = client.post('/api/cliente/password-reset/request', headers=ORIGIN,
                            json={'email': 'ana@example.com'})
        unknown = client.post('/api/cliente/password-reset/request', headers=ORIGIN,
                              json={'email': 'ninguem@example.com'})
        assert known.status_code == unknown.status_code == 200
        assert known.json() == unknown.json()
        with db() as c:
            body = c.execute(
                "SELECT body_text FROM email_outbox WHERE kind='client_password_reset' "
                'ORDER BY id DESC LIMIT 1').fetchone()['body_text']
        token = re.search(r'reset=([A-Za-z0-9_-]+)', body).group(1)
        ok = client.post('/api/cliente/password-reset/confirm', headers=ORIGIN, json={
            'token': token, 'password': 'nova-senha-2', 'confirm_password': 'nova-senha-2'})
        assert ok.status_code == 200, ok.text
        again = client.post('/api/cliente/password-reset/confirm', headers=ORIGIN, json={
            'token': token, 'password': 'outra-senha-3', 'confirm_password': 'outra-senha-3'})
        assert again.status_code == 400
        login = client.post('/api/cliente/login', headers=ORIGIN, json={
            'email': 'ana@example.com', 'password': 'nova-senha-2', 'remember': True})
        assert login.status_code == 200
        assert 'Max-Age=2592000' in login.headers['set-cookie']


def test_login_page_design_markers():
    setup_customer()
    with TestClient(app) as client:
        page = client.get('/cliente').text
        js = client.get('/static/cliente/cliente.js').text
    assert '© 2026–2027 Shelby Systems. Todos os direitos reservados.' in page
    assert 'cliente.js?v=2.7.0' in page and 'cliente.css?v=2.7.0' in page
    for marker in ('Bem-vindo de volta', 'Lembrar de mim', 'Esqueci minha senha',
                   'Entrar com telefone e código', 'Conhecer planos e assinar',
                   'SHELBY', 'SYSTEMS'):
        assert marker in js
    assert 'na palma da mão' not in js
