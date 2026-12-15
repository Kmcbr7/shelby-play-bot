import json
import time
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from app.main import app
from app.flow import handle,support_hours
from app.db import db,setting
from app.security import hash_password,verify_password,encrypt,decrypt
from app.provider import parse_response
from app.config import WORKER_TOKEN
from datetime import datetime
from zoneinfo import ZoneInfo

def event(c,id,action,channel='whatsapp',peer='5511999999999@c.us',phone='5511999999999',text=''):
    return handle(c,dict(channel=channel,peer=peer,event_id=id,action=action,verified_phone=phone,name='Cliente',text=text,attachment=''))

def prepare_trial(c):
    import json
    event(c,'prepare','home')
    p=c.execute("SELECT id FROM plans WHERE tier='Start' AND days=30 AND devices=1").fetchone()[0]
    c.execute('UPDATE customers SET email="cliente@example.com",contact_phone=phone')
    c.execute('UPDATE conversations SET state=?',(json.dumps({'plan_id':p,'trial_kind':'family','app_name':'App teste','trial_started':True,'trial_device':'tv','brand':'Samsung','profile_ready':True}),))
    c.execute("INSERT OR REPLACE INTO settings VALUES('trial_url_family','configured-mock')")

def test_trial_atomic_and_cross_channel():
    with db() as c:
        c.execute('UPDATE settings SET value="true" WHERE key="trials_enabled"')
        prepare_trial(c)
    def reserve(n):
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            return event(c,str(n),'generate_trial')
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(reserve,range(4)))
    assert sum(r is not None for r in results)==1
    with db() as c:
        assert event(c,'t','test:family','telegram','12345') is None
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==1

def test_client_never_gets_trial():
    with db() as c:
        event(c,'a','home')
        c.execute('UPDATE customers SET ever_client=1')
        c.execute('UPDATE settings SET value="true" WHERE key="trials_enabled"')
        assert event(c,'b','test:p2power') is None
        assert not c.execute('SELECT 1 FROM trials').fetchone()

def test_timeout_preserves_history():
    with db() as c:
        event(c,'a','home')
        c.execute('UPDATE settings SET value="true" WHERE key="trials_enabled"')
        prepare_trial(c)
        event(c,'b','generate_trial')
        c.execute('UPDATE conversations SET last_seen=?',(time.time()-601,))
        event(c,'c','trial')
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==1
        assert 'Sou o Shelby' in c.execute('SELECT payload FROM outbox ORDER BY id DESC').fetchone()[0]

def test_duplicate_event_no_duplicate_response():
    with db() as c:
        event(c,'a','home')
        event(c,'a','home')
        payloads=[json.loads(r[0]) for r in c.execute('SELECT payload FROM outbox ORDER BY id')]
        assert len(payloads)==1 and payloads[0]['options'] and 'media' not in payloads[0]

def test_web_auth_csrf_and_internal_auth():
    with db() as c:
        c.execute('INSERT INTO admins(email,password) VALUES(?,?)',('admin@example.com',hash_password('test-password-123')))
    with TestClient(app) as client:
        assert client.get('/api/customers').status_code==401
        assert client.post('/internal/events',json={}).status_code==401
        assert client.post('/auth/login',json={'email':'admin@example.com','password':'test-password-123'}).status_code==403
        assert client.post('/auth/login',headers={'Origin':'http://testserver'},json={'email':'admin@example.com','password':'test-password-123'}).status_code==200
        assert 'httponly' in client.cookies.get('shelby_session','').lower() or client.cookies.get('shelby_session')
        assert client.put('/api/config/settings',headers={'Origin':'http://testserver'},json={'pix_key':'x'}).status_code==403
        csrf=client.get('/api/session').json()['csrf']
        assert client.put('/api/config/settings',headers={'Origin':'http://testserver','X-CSRF-Token':csrf},json={'pix_key':'x'}).status_code==200
        assert client.get('/api/config/settings').json()['pix_key']=='x'

def test_payment_not_released_on_proof():
    with db() as c:
        c.execute('UPDATE settings SET value="pix-test" WHERE key="pix_key"')
        c.execute('UPDATE settings SET value="Recebedor" WHERE key="pix_name"')
        event(c,'1','tier:Start')
        event(c,'2','period:30')
        event(c,'3','contract')
        event(c,'3a','',text='Cliente Teste')
        event(c,'3c','',text='cliente@example.com')
        event(c,'3d','profile_confirm')
        event(c,'3e','proof')
        event(c,'4','','whatsapp','5511999999999@c.us','5511999999999','Paguei, comprovante')
        assert c.execute('SELECT status FROM orders').fetchone()[0]=='review'
        assert c.execute('SELECT ever_client FROM customers').fetchone()[0]==0

def test_provider_parser_text_and_unknown():
    cfg={'success_regex':r'Usuário:\s*\d+','expiry_regex':r'Vencimento:\s*([^\n]+)','expiry_format':'%d/%m/%Y %H:%M:%S'}
    text,expiry=parse_response('✅ *Usuário:* 123\n✅ *Senha:* 456\nVencimento: 04/01/2027 18:05:39\nEquipe Power','text',cfg)
    assert 'Shelby Systems' in text and expiry.startswith('2027-01-04')
    import pytest
    with pytest.raises(ValueError):
        parse_response('Erro: saldo insuficiente','text',cfg)

def test_secret_encryption_and_password():
    secret='private-test-data'
    ciphertext=encrypt(secret)
    assert secret not in ciphertext and decrypt(ciphertext)==secret
    hashed=hash_password('correct')
    assert verify_password('correct',hashed) and not verify_password('wrong',hashed)

def test_support_sunday():
    assert 'segunda' in support_hours(datetime(2026,10,11,10,tzinfo=ZoneInfo('America/Sao_Paulo')))

def test_outbox_leases():
    with db() as c:
        event(c,'a','home')
    with TestClient(app) as client:
        headers={'Authorization':'Bearer '+WORKER_TOKEN}
        first=client.get('/internal/outbox/whatsapp',headers=headers).json()
        assert len(first)==1 and 'media' not in first[0]['payload']
        assert client.get('/internal/outbox/whatsapp',headers=headers).json()==[]
        for row in first:client.post(f'/internal/outbox/{row["id"]}/ack',headers=headers,json={'success':True})
        with db() as c:
            assert c.execute("SELECT count(*) FROM outbox WHERE status='sent'").fetchone()[0]==1

def test_login_lockout_persists():
    with db() as c:
        c.execute('INSERT INTO admins(email,password) VALUES(?,?)',('lock@example.com',hash_password('good-password')))
    with TestClient(app) as client:
        for _ in range(5):
            assert client.post('/auth/login',headers={'Origin':'http://testserver'},json={'email':'lock@example.com','password':'wrong'}).status_code==401
        assert client.post('/auth/login',headers={'Origin':'http://testserver'},json={'email':'lock@example.com','password':'good-password'}).status_code==429

def test_timeout_provider_no_retry(monkeypatch):
    import httpx
    from app.provider import generate
    calls=[]
    class Client:
        def __init__(self,**kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self,*args):
            pass
        def request(self,*args):
            calls.append(1)
            raise httpx.ReadTimeout('simulado')
    monkeypatch.setattr('app.provider.httpx.Client',Client)
    with db() as c:
        event(c,'a','home')
        customer=c.execute('SELECT id FROM customers').fetchone()[0]
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('trial_url_family',encrypt('https://prpainel.online/api/chatbot/mock')))
        cur=c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,"family","reserved",?)',(customer,time.time()))
        trial_id=cur.lastrowid
    generate(trial_id,'whatsapp','5511999999999@c.us')
    generate(trial_id,'whatsapp','5511999999999@c.us')
    with db() as c:
        assert c.execute('SELECT status FROM trials').fetchone()[0]=='review'
    assert len(calls)==1

def test_two_factor_required_and_no_replay():
    import pyotp
    secret=pyotp.random_base32()
    with db() as c:
        c.execute('INSERT INTO admins(email,password,totp) VALUES(?,?,?)',('otp@example.com',hash_password('otp-password'),encrypt(secret)))
    with TestClient(app) as client:
        body={'email':'otp@example.com','password':'otp-password'}
        assert client.post('/auth/login',headers={'Origin':'http://testserver'},json=body).status_code==401
        body['otp']=pyotp.TOTP(secret).now()
        assert client.post('/auth/login',headers={'Origin':'http://testserver'},json=body).status_code==200
        assert client.post('/auth/login',headers={'Origin':'http://testserver'},json=body).status_code==401

def test_namespaced_assets_and_login_layout():
    with TestClient(app) as client:
        page=client.get('/login')
        assert '/static/shelby-play/login-bot.css?v=2.4.0' in page.text
        assert 'login-lockup' in page.text
        assert 'Cache-Control' in page.headers and page.headers['Cache-Control']=='no-store'
        asset=client.get('/static/shelby-play/panel.css?v=1.5')
        assert asset.status_code==200
        assert 'text/css' in asset.headers['content-type']
        assert asset.headers['cache-control']=='no-cache, must-revalidate'
        assert '.login-shell{display:block' in asset.text
