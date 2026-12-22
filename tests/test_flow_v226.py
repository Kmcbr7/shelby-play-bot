"""Percursos completos com fornecedor simulado; não geram testes reais."""
import json
import time
import pytest
import httpx
from fastapi.testclient import TestClient
from app.db import db
from app.flow import handle
from app.main import app
from app.provider import generate
from app.security import encrypt, decrypt, hash_password
from app.trial_flow import CLIENT_TRIALS
from app.trial_catalog import TRIAL_CATALOG

PHONE='5511977774444'
_serial=0

def step(c,action='',text='',channel='whatsapp',phone=PHONE):
    global _serial
    _serial+=1
    peer=PHONE+'@c.us' if channel=='whatsapp' else '226001'
    result=handle(c,dict(channel=channel,peer=peer,event_id=f'226:{_serial}',verified_phone=phone,name='Maria Silva',action=action,text=text))
    row=c.execute('SELECT payload FROM outbox WHERE channel=? AND peer=? ORDER BY id DESC',(channel,peer)).fetchone()
    return result,json.loads(row[0]) if row else {}

def configure(c):
    c.execute("UPDATE settings SET value='true' WHERE key='trials_enabled'")
    for kind in CLIENT_TRIALS:
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('trial_url_'+kind,encrypt('https://prpainel.online/api/chatbot/fake-'+kind)))
    aid=c.execute('INSERT INTO apps(name,price,validity,brands,instructions,active,license_type) VALUES(?,?,?,?,?,1,?)',('Player demonstrativo',0,'Consulte o app','','Use os campos recebidos para entrar.','free')).lastrowid
    return aid

def prepare(c,device='tv',channel='whatsapp'):
    aid=configure(c)
    def s(action):return step(c,action,channel=channel)
    s('home');s('plans');s('tier:Start')
    _,p=s('period:30')
    assert [a for a,_ in p['options']]==['contract','trial','plans','home']
    s('trial');s('trialdevice:'+device)
    if device=='tv':s('brand:Samsung')
    else:s('platform:'+{'mobile':'Android','box':'Android TV','computer':'Windows'}[device])
    s('have_app');s('trialapp:'+str(aid));_,p=s('app_ready')
    return aid,p

def find_mode(c,kind,p,channel):
    while 'test:'+kind not in dict(p['options']):
        more=next((a for a,_ in p['options'] if a.startswith('trial_modes:') and 'Mais' in dict(p['options'])[a]),None)
        assert more, (kind,p)
        _,p=step(c,more,channel=channel)
    return p

@pytest.mark.parametrize('channel',['whatsapp','telegram'])
@pytest.mark.parametrize('kind',list(CLIENT_TRIALS))
def test_tv_all_configured_modes_call_exact_supplier_and_no_order(channel,kind,monkeypatch):
    calls=[]
    class Supplier:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def request(self,method,url):
            calls.append((method,url))
            return httpx.Response(200,text='Usuário: DEMO123\nSenha: DEMO456\nVencimento: 20/10/2026 18:00:00',request=httpx.Request(method,url))
    monkeypatch.setattr('app.provider.httpx.Client',Supplier)
    with db() as c:
        _,p=prepare(c,'tv',channel)
        p=find_mode(c,kind,p,channel)
        assert len(p['options'])<=10 and 'https://prpainel' not in json.dumps(p)
        _,p=step(c,'test:'+kind,channel=channel)
        assert 'e-mail' in p['text']
        _,p=step(c,text='maria@example.com',channel=channel)
        assert CLIENT_TRIALS[kind][0] in p['text']
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==0
        result,_=step(c,'profile_confirm',channel=channel)
        assert result and c.execute('SELECT kind FROM trials').fetchone()[0]==kind
        assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==0
    generate(*result)
    generate(*result)
    assert calls==[('GET','https://prpainel.online/api/chatbot/fake-'+kind)]
    with db() as c:
        t=c.execute('SELECT * FROM trials').fetchone()
        assert t['status']=='generated'
        payload=json.loads(c.execute('SELECT payload FROM outbox ORDER BY id DESC').fetchone()[0])
        assert 'DEMO123' in payload['text'] and 'prpainel' not in payload['text']
        assert [a for a,_ in payload['options']]==['access_instructions','trial_contract','access_help','home']
        _,p=step(c,'access_instructions',channel=channel)
        assert 'Player demonstrativo' in p['text']
        # Voltar / trocar dispositivo ou canal não permite gerar outro.
        step(c,'plans',channel=channel);step(c,'tier:Start',channel=channel)
        _,p=step(c,'period:30',channel=channel)
        assert 'trial' not in dict(p['options'])
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==1

@pytest.mark.parametrize('channel',['whatsapp','telegram'])
@pytest.mark.parametrize('device,kind',[('mobile','family'),('mobile','p2p_family'),('box','adult'),('computer','p2p_adult')])
def test_other_devices_finish_automatic_reservation(device,kind,channel):
    with db() as c:
        _,p=prepare(c,device,channel)
        if device=='mobile':
            # As 4 opções SHELBY TV aprovadas aparecem em qualquer dispositivo.
            assert [a for a,_ in p['options'] if a.startswith('test:')]==['test:adult','test:family','test:p2p_adult','test:p2p_family']
        p=find_mode(c,kind,p,channel)
        step(c,'test:'+kind,channel=channel)
        step(c,text='maria@example.com',channel=channel)
        result,_=step(c,'profile_confirm',channel=channel)
        assert result
        t=c.execute('SELECT * FROM trials').fetchone()
        assert json.loads(t['context'])['trial_device']==device and t['kind']==kind
        assert c.execute('SELECT count(*) FROM tickets').fetchone()[0]==0


def test_legacy_trial_button_blocked_even_with_spoofed_context():
    with db() as c:
        _,p=prepare(c,'mobile')
        _,p=step(c,'test:pixelp2')
        assert 'etapa anterior' in p['text']
        state=json.loads(c.execute('SELECT state FROM conversations').fetchone()[0])
        state.update(profile_ready=True,trial_kind='pixelp2')
        c.execute('UPDATE conversations SET state=?',(json.dumps(state),))
        result,_=step(c,'generate_trial')
        assert result is None and not c.execute('SELECT 1 FROM trials').fetchone()


def test_app_mapping_and_removed_or_disabled_link_checked_again_at_generation():
    with db() as c:
        aid,p=prepare(c,'mobile')
        c.execute('UPDATE apps SET trial_kinds="family" WHERE id=?',(aid,))
        step(c,'install_app');step(c,'trialapp:'+str(aid));_,p=step(c,'app_ready')
        assert [a for a,_ in p['options'] if a.startswith('test:')]==['test:family']
        step(c,'test:family');step(c,text='maria@example.com')
        c.execute('DELETE FROM settings WHERE key="trial_url_family"')
        r,_=step(c,'profile_confirm')
        assert r is None and not c.execute('SELECT 1 FROM trials').fetchone()


def test_return_menu_cancels_data_entry_and_old_trial_button_cannot_charge():
    with db() as c:
        _,p=prepare(c)
        step(c,'test:adult')
        step(c,text='menu')
        _,p=step(c,'profile_confirm')
        assert 'etapa anterior' in p['text']
        assert not c.execute('SELECT 1 FROM orders').fetchone()
        assert not c.execute('SELECT 1 FROM trials').fetchone()


def test_activation_details_encrypted_and_available_only_in_admin_order():
    with db() as c:
        aid=c.execute('INSERT INTO apps(name,price,validity,brands,instructions,active) VALUES(?,?,?,?,?,1)',('Player pago',1800,'12 meses','Samsung','Informe MAC e chave')).lastrowid
        step(c,'home')
        c.execute('UPDATE customers SET email="maria@example.com"')
        c.execute('UPDATE settings SET value="pix-demo" WHERE key="pix_key"')
        c.execute('UPDATE settings SET value="Exemplo" WHERE key="pix_name"')
        _,p=step(c,'apps')
        assert p['options'][0][0]=='app:'+str(aid)
        step(c,'app:'+str(aid));step(c,'app_contract')
        _,p=step(c,text='MAC 00:11:22:33:44:55; chave 12345')
        assert 'R$ 18,00' in p['text'] and '12345' in p['text']
        step(c,'profile_confirm')
        order=c.execute('SELECT * FROM orders').fetchone()
        assert order['purpose']=='activation' and order['plan_id'] is None
        assert '12345' not in order['activation_data']
        assert '12345' in decrypt(order['activation_data'])
        state=c.execute('SELECT state FROM conversations').fetchone()[0]
        assert '12345' not in state
        oid=order['id']
        c.execute('INSERT INTO admins(email,password) VALUES(?,?)',('v226@example.com',hash_password('example-password-123')))
    with TestClient(app) as client:
        assert client.get('/api/ui/order/'+str(oid)).status_code==401
        assert client.post('/auth/login',headers={'Origin':'http://testserver'},json={'email':'v226@example.com','password':'example-password-123'}).status_code==200
        r=client.get('/api/ui/order/'+str(oid))
        assert '12345' in r.json()['activation_data'] and r.headers['cache-control']=='no-store'
        assert 'activation_data' not in client.get('/api/ui/list/orders').json()['items'][0]


def test_large_app_menu_is_paginated_for_whatsapp_list_limit():
    with db() as c:
        for n in range(18):
            c.execute('INSERT INTO apps(name,price,validity,active) VALUES(?,?,?,1)',(f'Player {n:02}',1000,'12 meses'))
        _,p=step(c,'apps')
        found=set()
        while True:
            assert len(p['options'])<=10
            found.update(a for a,_ in p['options'] if a.startswith('app:'))
            more=next((a for a,label in p['options'] if a.startswith('menu_page:') and 'Mais' in label),None)
            if not more:break
            _,p=step(c,more)
        assert len(found)==18


def test_unverified_telegram_handoff_keeps_identity_without_crashing():
    with db() as c:
        step(c,'home',channel='telegram',phone=None)
        step(c,'support:human',channel='telegram',phone=None)
        _,p=step(c,text='Preciso instalar no iPhone',channel='telegram',phone=None)
        assert 'Solicitação #' in p['text']
        assert c.execute('SELECT paused FROM conversations').fetchone()[0]==1


def test_app_modalities_are_validated_and_preserved_for_old_api_clients():
    with db() as c:
        c.execute('INSERT INTO admins(email,password) VALUES(?,?)',('apps226@example.com',hash_password('example-password-123')))
    with TestClient(app) as client:
        client.post('/auth/login',headers={'Origin':'http://testserver'},json={'email':'apps226@example.com','password':'example-password-123'})
        headers={'Origin':'http://testserver','X-CSRF-Token':client.get('/api/session').json()['csrf']}
        body=dict(name='Player iOS',price=0,validity='Consulte',active=True,brands='iOS',license_type='free',store_url='https://apps.apple.com/app/id123456789',trial_kinds='family,iptv_p2p')
        assert client.post('/api/apps',headers=headers,json=body).status_code==200
        with db() as c:aid=c.execute('SELECT id FROM apps').fetchone()[0]
        old_body={k:v for k,v in body.items() if k!='trial_kinds'}
        assert client.put('/api/apps/'+str(aid),headers=headers,json=old_body).status_code==200
        with db() as c:assert c.execute('SELECT trial_kinds FROM apps').fetchone()[0]=='family,iptv_p2p'
        assert client.put('/api/apps/'+str(aid),headers=headers,json={**body,'trial_kinds':'invalid'}).status_code==422
        assert client.get('/api/apps').status_code==200
