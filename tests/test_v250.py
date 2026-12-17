"""v2.5.0 · Estúdio do Bot + Área do Cliente."""
import json
import re
import time
from contextlib import contextmanager
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.main import app
from app.db import db
from app.flow import handle
from app.security import hash_password
from app import studio, client_area

ORIGIN = {'Origin': 'http://testserver'}


@contextmanager
def admin():
    with db() as c:
        c.execute('INSERT INTO admins(email,password) VALUES(?,?)', ('v25@example.com', hash_password('test-password-v25')))
    with TestClient(app) as client:
        assert client.post('/auth/login', headers=ORIGIN, json={'email': 'v25@example.com', 'password': 'test-password-v25'}).status_code == 200
        client.headers.update({**ORIGIN, 'X-CSRF-Token': client.get('/api/session').json()['csrf']})
        yield client


def customer(phone='5562999990001', ever=1, days=10, name='Ana Souza'):
    exp = (datetime.now() + timedelta(days=days)).strftime('%d/%m/%Y %H:%M:%S') if ever else ''
    with db() as c:
        cid = c.execute('INSERT INTO customers(name,phone,contact_phone,ever_client,plan,expires,devices) VALUES(?,?,?,?,?,?,1)', (name, phone, phone, ever, 'Start' if ever else '', exp)).lastrowid
        c.execute('INSERT INTO identities VALUES("whatsapp",?,?)', (phone + '@c.us', cid))
    return cid


def enable_portal():
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES('client_area_enabled','true')")


def last_otp_code(peer):
    with db() as c:
        row = c.execute('SELECT payload FROM outbox WHERE peer=? ORDER BY id DESC LIMIT 1', (peer,)).fetchone()
    return re.search(r'(\d{6})', json.loads(row['payload'])['text']).group(1)


def ev(text='', action='', peer='5562999990001@c.us', name='Ana Souza', i=[0]):
    i[0] += 1
    return {'channel': 'whatsapp', 'peer': peer, 'event_id': f'v25-{i[0]}-{time.time()}', 'name': name, 'text': text, 'action': action, 'verified_phone': None}


def outbox_texts(peer='5562999990001@c.us'):
    with db() as c:
        return [json.loads(r['payload']) for r in c.execute('SELECT payload FROM outbox WHERE peer=? ORDER BY id', (peer,))]


# ------------------------------------------------------------------ estúdio

def test_flow_byte_identical_without_publication():
    customer()
    with db() as c:
        handle(c, ev(action='about'))
    with db() as c:
        c.execute('DELETE FROM outbox')
        c.execute("INSERT INTO bot_studio_versions(status,config,created) VALUES('draft',?,?)", (json.dumps({'steps': {'about': {'todos': {'text': 'NOVO', 'buttons': {}}}}}), time.time()))
        handle(c, ev(action='about'))
    msg = outbox_texts()[-1]
    assert msg['text'].startswith('✨ Conheça a Shelby Systems\n\nTrabalhamos')
    assert msg['options'] == [['home', '↩️ Menu principal']]


def test_publish_segments_priority_and_rollback():
    customer()
    cfg = {'steps': {'welcome': {
        'todos': {'text': 'Oi {primeiro_nome}! Portal: {link_area_cliente}', 'buttons': {'services': {'label': 'Meus serviços'}}},
        'whatsapp': {'text': 'Canal WA {nome}'},
        'ativo': {'text': '{saudacao}, cliente ativo {primeiro_nome}', 'buttons': {'support': {'hidden': True}}},
    }}}
    with db() as c:
        studio.save_draft(c, cfg, 'admin')
        v1 = studio.publish(c, 'admin', 'primeira')
        handle(c, ev('oi'))
    msg = outbox_texts()[-1]
    assert re.match(r'(Boa madrugada|Bom dia|Boa tarde|Boa noite), cliente ativo Ana$', msg['text'])
    ids = [o[0] for o in msg['options']]
    assert 'support' not in ids and ['services', 'Meus serviços'] in msg['options']
    # Segmento "novo" cai para o canal (prioridade segmento > canal > todos).
    customer(phone='5562999990002', ever=0, name='Bruno Lima')
    with db() as c:
        handle(c, ev('oi', peer='5562999990002@c.us', name='Bruno Lima'))
    assert outbox_texts('5562999990002@c.us')[-1]['text'] == 'Canal WA Bruno Lima'
    # Nova versão e rollback para a primeira.
    with db() as c:
        studio.save_draft(c, {'steps': {'welcome': {'todos': {'text': 'Versão dois'}}}}, 'admin')
        v2 = studio.publish(c, 'admin', 'segunda')
        assert studio.published(c)['id'] == v2
        assert c.execute("SELECT status FROM bot_studio_versions WHERE id=?", (v1,)).fetchone()['status'] == 'archived'
        v3 = studio.rollback(c, v1, 'admin')
        assert studio.published(c)['id'] == v3 and studio.published(c)['config'] == studio.validate(cfg)
        studio.unpublish(c)
        assert studio.published(c) is None


def test_validate_rejects_unknown_and_hide_only_on_welcome():
    import pytest
    with pytest.raises(ValueError):
        studio.validate({'steps': {'nao_existe': {'todos': {'text': 'x'}}}})
    with pytest.raises(ValueError):
        studio.validate({'steps': {'about': {'vip': {'text': 'x'}}}})
    clean = studio.validate({'steps': {'plans': {'todos': {'buttons': {'tier:Start': {'hidden': True}}}}}})
    assert clean == {'steps': {}}


def test_studio_api_and_simulator_isolation():
    customer()
    with admin() as client:
        assert client.get('/api/studio').json()['published'] is None
        cfg = {'steps': {'welcome': {'novo': {'text': 'Simulado {primeiro_nome}'}}}}
        assert client.put('/api/studio/draft', json={'config': cfg}).status_code == 200
        with db() as c:
            before = {t: c.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in ('outbox', 'customers', 'orders', 'tickets', 'conversations', 'events')}
        r = client.post('/api/studio/sim/start', json={'segment': 'novo', 'channel': 'whatsapp', 'config': cfg}).json()
        assert r['messages'][-1]['text'] == 'Simulado Cliente'
        sid = r['session']
        r = client.post(f'/api/studio/sim/{sid}/send', json={'action': 'plans', 'config': cfg}).json()
        assert r['messages'][-1]['text'].startswith('💳 Planos e contratação')
        # Pedido de atendimento no simulador não cria ticket real.
        client.post(f'/api/studio/sim/{sid}/send', json={'action': 'support:human'})
        r = client.post(f'/api/studio/sim/{sid}/send', json={'text': 'Preciso de ajuda'}).json()
        assert r['paused'] is True
        with db() as c:
            after = {t: c.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in before}
        assert before == after
        assert client.post(f'/api/studio/sim/{sid}/end').json()['ok']
        assert client.post('/api/studio/sim/nao-hex/send', json={'text': 'x'}).status_code == 400
        assert client.post('/api/studio/publish', json={'note': 'ok'}).status_code == 200
        hist = client.get('/api/studio').json()
        assert hist['published'] and hist['draft'] is None and len(hist['history']) == 1
    with TestClient(app) as anon:
        assert anon.get('/api/studio').status_code == 401


def test_simulator_secrets_not_copied():
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES('telegram_token','super-secreto')")
        c.execute("INSERT OR REPLACE INTO settings VALUES('payment_provider','mercadopago')")
    sid = studio.create_sandbox('ativo', 'telegram')
    conn = studio.sandbox_connect(sid)
    try:
        keys = {r['key']: r['value'] for r in conn.execute('SELECT key,value FROM settings')}
        assert 'telegram_token' not in keys and keys['payment_provider'] == 'manual'
    finally:
        conn.close()
        studio.drop_sandbox(sid)
    with db() as c:
        c.execute("UPDATE settings SET value='manual' WHERE key='payment_provider'")
        c.execute("DELETE FROM settings WHERE key='telegram_token'")


# ------------------------------------------------------------------ área do cliente

def test_portal_disabled_by_default():
    with TestClient(app) as client:
        assert client.get('/cliente').status_code == 404
        assert client.post('/api/cliente/otp', headers=ORIGIN, json={'phone': '62999990001'}).status_code == 404


def test_otp_login_session_and_logout():
    enable_portal()
    cid = customer()
    with TestClient(app) as client:
        assert client.get('/cliente').status_code == 200
        r = client.post('/api/cliente/otp', headers=ORIGIN, json={'phone': '(62) 99999-0001'})
        assert r.status_code == 200
        unknown = client.post('/api/cliente/otp', headers=ORIGIN, json={'phone': '62988887777'})
        assert unknown.json() == r.json()  # mesma resposta exista ou não
        code = last_otp_code('5562999990001@c.us')
        with db() as c:
            assert c.execute('SELECT code_hash FROM client_otps WHERE phone="5562999990001"').fetchone()['code_hash'] != code
        assert client.get('/api/cliente/me').status_code == 401
        assert client.post('/api/cliente/verify', headers=ORIGIN, json={'phone': '62999990001', 'code': '000000' if code != '000000' else '111111'}).status_code == 400
        ok = client.post('/api/cliente/verify', headers=ORIGIN, json={'phone': '62999990001', 'code': code})
        assert ok.status_code == 200
        cookie = ok.headers['set-cookie']
        assert 'shelby_cliente=' in cookie and 'HttpOnly' in cookie and 'Max-Age=2592000' in cookie and 'SameSite=lax' in cookie
        me = client.get('/api/cliente/me').json()
        assert me['customer']['name'] == 'Ana Souza' and me['customer']['status'] == 'ativo' and me['customer']['expires_ts'] > time.time()
        # Código não pode ser reutilizado.
        assert client.post('/api/cliente/verify', headers=ORIGIN, json={'phone': '62999990001', 'code': code}).status_code == 400
        assert client.post('/api/cliente/logout', headers=ORIGIN).status_code == 200
        assert client.get('/api/cliente/me').status_code == 401
    with db() as c:
        assert c.execute('SELECT count(*) FROM client_sessions WHERE customer_id=?', (cid,)).fetchone()[0] == 0


def test_otp_limits_attempts_cooldown_and_expiry():
    enable_portal()
    customer()
    with TestClient(app) as client:
        client.post('/api/cliente/otp', headers=ORIGIN, json={'phone': '62999990001'})
        assert client.post('/api/cliente/otp', headers=ORIGIN, json={'phone': '62999990001'}).status_code == 429
        code = last_otp_code('5562999990001@c.us')
        wrong = '123456' if code != '123456' else '654321'
        for _ in range(5):
            assert client.post('/api/cliente/verify', headers=ORIGIN, json={'phone': '62999990001', 'code': wrong}).status_code == 400
        # Após 5 tentativas o código fica inválido mesmo correto.
        assert client.post('/api/cliente/verify', headers=ORIGIN, json={'phone': '62999990001', 'code': code}).status_code == 400
        with db() as c:
            c.execute('UPDATE client_otps SET created=created-120')
        client.post('/api/cliente/otp', headers=ORIGIN, json={'phone': '62999990001'})
        code = last_otp_code('5562999990001@c.us')
        with db() as c:
            c.execute('UPDATE client_otps SET expires=? WHERE used=0', (time.time() - 1,))
        assert client.post('/api/cliente/verify', headers=ORIGIN, json={'phone': '62999990001', 'code': code}).status_code == 400
        assert client.post('/api/cliente/otp', headers={'Origin': 'https://evil.example'}, json={'phone': '62999990001'}).status_code == 403


def test_otp_telegram_fallback_and_ninth_digit():
    with db() as c:
        cid = c.execute('INSERT INTO customers(name,phone,ever_client) VALUES("Caio","556299990003",1)').lastrowid
        c.execute('INSERT INTO identities VALUES("telegram","777",?)', (cid,))
        client_area.request_otp(c, '62 9 9999-0003')  # número com o nono dígito
        row = c.execute('SELECT channel,peer FROM outbox ORDER BY id DESC LIMIT 1').fetchone()
    assert (row['channel'], row['peer']) == ('telegram', '777')


def login(client, phone='62999990001', peer='5562999990001@c.us'):
    client.post('/api/cliente/otp', headers=ORIGIN, json={'phone': phone})
    assert client.post('/api/cliente/verify', headers=ORIGIN, json={'phone': phone, 'code': last_otp_code(peer)}).status_code == 200


def test_tickets_flow_with_admin_reply_and_close():
    enable_portal()
    cid = customer()
    with TestClient(app) as client:
        login(client)
        r = client.post('/api/cliente/tickets', headers=ORIGIN, json={'subject': 'Canal travando', 'text': 'A TV trava no canal 5'})
        tid = r.json()['id']
        assert client.post(f'/api/cliente/tickets/{tid}/messages', headers=ORIGIN, json={'text': 'Também no celular'}).status_code == 200
        assert client.post('/api/cliente/tickets', headers=ORIGIN, json={'subject': 'x', 'text': 'y'}).status_code == 400
    with db() as c:
        outbox_before = c.execute('SELECT count(*) FROM outbox').fetchone()[0]
    with admin() as adm:
        lst = adm.get('/api/client-area/tickets').json()
        t = [x for x in lst['tickets'] if x['id'] == tid][0]
        assert t['origin'] == 'cliente' and len(t['messages']) == 2
        assert adm.post(f'/api/tickets/{tid}/action', json={'action': 'reply', 'text': 'Reinicie o app, por favor.'}).status_code == 200
        assert adm.post(f'/api/tickets/{tid}/action', json={'action': 'close'}).status_code == 200
    with db() as c:
        assert c.execute('SELECT count(*) FROM outbox').fetchone()[0] == outbox_before  # nada vai para workers
    with TestClient(app) as client:
        with db() as c:
            c.execute('UPDATE client_otps SET created=created-120')
        login(client)
        me = client.get('/api/cliente/me').json()
        t = [x for x in me['tickets'] if x['id'] == tid][0]
        assert t['status'] == 'closed' and t['messages'][-1]['direction'] == 'outgoing'
        assert client.post(f'/api/cliente/tickets/{tid}/messages', headers=ORIGIN, json={'text': 'Oi'}).status_code == 409
    with db() as c:
        assert client_area.session_customer(c, 'token-falso') is None


def test_renewal_manual_pix_and_proof():
    enable_portal()
    customer()
    with db() as c:
        c.execute("UPDATE plans SET price=3500,active=1 WHERE tier='Start' AND devices=1 AND days=30")
        plan_id = c.execute("SELECT id FROM plans WHERE tier='Start' AND devices=1 AND days=30").fetchone()['id']
        c.execute("INSERT OR REPLACE INTO settings VALUES('pix_key','chave@shelby.com')")
        c.execute("INSERT OR REPLACE INTO settings VALUES('pix_name','Shelby Systems')")
    with TestClient(app) as client:
        login(client)
        me = client.get('/api/cliente/me').json()
        assert plan_id in [p['id'] for p in me['renew_plans']] and me['payment_mode'] == 'manual'
        r = client.post('/api/cliente/renew', headers=ORIGIN, json={'plan_id': plan_id}).json()
        assert r['mode'] == 'manual' and r['pix_key'] == 'chave@shelby.com' and r['amount'] == 3500
        again = client.post('/api/cliente/renew', headers=ORIGIN, json={'plan_id': plan_id}).json()
        assert again['order'] == r['order']  # reaproveita o pedido pendente
        st = client.get(f'/api/cliente/orders/{r["order"]}/status').json()
        assert st['status'] == 'awaiting_payment' and not st['paid']
        png = b'\x89PNG\r\n\x1a\n' + b'0' * 50
        up = client.post(f'/api/cliente/orders/{r["order"]}/proof', headers=ORIGIN, files={'file': ('p.png', png, 'image/png')})
        assert up.status_code == 200
        assert client.get(f'/api/cliente/orders/{r["order"]}/status').json()['status'] == 'review'
    with db() as c:
        o = c.execute('SELECT * FROM orders WHERE id=?', (r['order'],)).fetchone()
        assert o['purpose'] == 'renewal' and o['channel'] == 'whatsapp' and o['peer'] == '5562999990001@c.us'


def test_renewal_auto_pix_polling(monkeypatch):
    enable_portal()
    customer()
    import app.payments as payments
    with db() as c:
        c.execute("UPDATE plans SET price=3500,active=1 WHERE tier='Start' AND devices=1 AND days=30")
        plan_id = c.execute("SELECT id FROM plans WHERE tier='Start' AND devices=1 AND days=30").fetchone()['id']
    monkeypatch.setattr(payments, 'automatic_enabled', lambda c: True)
    monkeypatch.setattr(payments, 'provider_of', lambda c: 'mercadopago')
    monkeypatch.setattr(payments, 'configured', lambda c, provider=None: True)
    monkeypatch.setattr(payments, 'snapshot', lambda c: {'provider': 'mercadopago'})
    monkeypatch.setitem(payments.CREATE, 'mercadopago', lambda cfg, oid, amount, d, e, n: {'external_id': 'x1', 'copy_paste': '000201PIXDEMO', 'qr_base64': 'iVBORw0KGgo=', 'ticket_url': '', 'expires': time.time() + 1800})
    monkeypatch.setitem(payments.STATUS, 'mercadopago', lambda cfg, charge: ('paid', charge['amount']))
    with TestClient(app) as client:
        login(client)
        r = client.post('/api/cliente/renew', headers=ORIGIN, json={'plan_id': plan_id}).json()
        assert r['mode'] == 'auto' and r['copy_paste'] == '000201PIXDEMO'
        st = client.get(f'/api/cliente/orders/{r["order"]}/status').json()
        assert st['paid'] is True
    assert any('Pagamento confirmado' in m['text'] for m in outbox_texts())


def test_link_variable_and_setting_exposed():
    customer()
    with db() as c:
        studio.save_draft(c, {'steps': {'support': {'todos': {'text': 'Acesse {link_area_cliente}'}}}})
        studio.publish(c)
        handle(c, ev(action='support'))
    assert outbox_texts()[-1]['text'] == 'Acesse http://testserver/cliente'
    with admin() as adm:
        assert 'client_area_enabled' in adm.get('/api/config/settings').json()
        assert adm.put('/api/client-area/settings', json={'client_area_enabled': 'talvez'}).status_code == 400
        assert adm.put('/api/client-area/settings', json={'client_area_enabled': 'true'}).status_code == 200
    with TestClient(app) as client:
        assert client.get('/cliente').status_code == 200
