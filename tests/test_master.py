"""Privilégios Master por identidade de transporte; nenhum fornecedor real."""
import json
import time
import httpx
import pytest
from fastapi.testclient import TestClient
from app.db import db
from app.main import app
from app.master import canonical_contacts,is_master
from app.provider import generate
from app.flow import handle
from app.security import encrypt,decrypt
from app.config import WORKER_TOKEN
from test_flow_v226 import configure,step,PHONE
from test_panel_v2 import admin

TG='226001'

def enable(c):
    configure(c)
    for k,v in [('master_enabled','true'),('master_whatsapp_phones',PHONE),('master_telegram_ids',TG)]:
        c.execute('UPDATE settings SET value=? WHERE key=?',(v,k))


def supplier_mock(monkeypatch,fail=False):
    calls=[]
    class Supplier:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def request(self,method,url):
            calls.append(url)
            if fail:raise httpx.ReadTimeout('simulado')
            return httpx.Response(200,text='Usuário: MASTERDEMO\nSenha: DEMOSENHA',request=httpx.Request(method,url))
    monkeypatch.setattr('app.provider.httpx.Client',Supplier)
    return calls


@pytest.mark.parametrize('channel,value',[('whatsapp','+55 (11) 97777-4444'),('telegram','226001')])
def test_canonical_master_contacts(channel,value):
    assert canonical_contacts(value,channel)==(PHONE if channel=='whatsapp' else TG)


@pytest.mark.parametrize('channel,value',[('whatsapp','admin'),('whatsapp','1234'),('telegram','@owner'),('telegram','-1001234567'),('telegram','abc')])
def test_invalid_or_group_contacts_are_rejected(channel,value):
    with pytest.raises(ValueError):canonical_contacts(value,channel)


def test_only_verified_whatsapp_or_exact_telegram_id_are_master():
    with db() as c:
        enable(c)
        assert is_master(c,{'channel':'whatsapp','peer':PHONE+'@c.us','verified_phone':PHONE})
        assert not is_master(c,{'channel':'whatsapp','peer':PHONE+'@c.us','text':PHONE,'name':'Master'})
        assert not is_master(c,{'channel':'whatsapp','peer':PHONE+'@c.us','verified_phone':'5511900000000'})
        assert is_master(c,{'channel':'telegram','peer':'conn:14:'+TG})
        assert not is_master(c,{'channel':'telegram','peer':'777777','verified_phone':PHONE,'username':'Master'})
        assert not is_master(c,{'channel':'telegram','peer':'-100'+TG})
        c.execute('UPDATE settings SET value="false" WHERE key="master_enabled"')
        assert not is_master(c,{'channel':'telegram','peer':TG})


@pytest.mark.parametrize('channel',['whatsapp','telegram'])
def test_master_repeated_generation_does_not_change_customer_trial_history(channel,monkeypatch):
    calls=supplier_mock(monkeypatch)
    with db() as c:
        enable(c)
        _,p=step(c,'home',channel=channel)
        assert 'master_home' in dict(p['options'])
        cid=c.execute('SELECT id FROM customers').fetchone()[0]
        c.execute('UPDATE customers SET ever_client=1')
        client_tid=c.execute('INSERT INTO trials(customer_id,kind,status,created,response) VALUES(?,"family","review",?,?)',(cid,time.time(),encrypt('histórico preservado'))).lastrowid
    for _ in range(3):
        with db() as c:
            step(c,'master_home',channel=channel)
            step(c,'master_catalog',channel=channel)
            result,p=step(c,'master_test:iptv_p2p',channel=channel)
            assert result['master_trial'] and 'Master #' in p['text']
        generate(result['trial_id'],result['channel'],result['peer'],master=True)
    assert len(calls)==3
    with db() as c:
        assert c.execute('SELECT count(*) FROM master_trials WHERE status="generated"').fetchone()[0]==3
        row=c.execute('SELECT * FROM trials WHERE id=?',(client_tid,)).fetchone()
        assert row['status']=='review' and decrypt(row['response'])=='histórico preservado'
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==0
        _,p=step(c,'master_history',channel=channel)
        assert p['text'].count('Acesso recebido')==3


@pytest.mark.parametrize('channel',['whatsapp','telegram'])
def test_regular_contacts_never_get_master_commands(channel):
    with db() as c:
        configure(c)
        for action in ['master_home','master_catalog','master_history','master_status','master_test:iptv_p2p']:
            result,p=step(c,action,channel=channel)
            assert result is None
        assert not c.execute('SELECT 1 FROM master_trials').fetchone()
        assert not c.execute('SELECT 1 FROM trials').fetchone()


def test_master_telegram_id_can_test_segmented_flow_without_sharing_phone(monkeypatch):
    supplier_mock(monkeypatch)
    with db() as c:
        aid=configure(c)
        for k,v in [('master_enabled','true'),('master_telegram_ids',TG)]:c.execute('UPDATE settings SET value=? WHERE key=?',(v,k))
        def s(action):return step(c,action,channel='telegram',phone=None)
        s('home');_,p=s('trial_start')
        assert not p['request_contact']
        s('trialdevice:mobile');s('platform:Android');s('have_app');s('trialapp:'+str(aid));s('app_ready')
        result,p=s('test:p2power')
        assert result['master_trial']
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==0
        assert c.execute('SELECT phone FROM customers').fetchone()[0] is None


def test_master_click_duplicates_and_pending_generation_do_not_duplicate_requests():
    with db() as c:
        enable(c);step(c,'master_catalog')
        result,_=step(c,'master_test:iptv_p2p')
        assert result
        assert step(c,'master_test:iptv_p2p')[0] is None
        step(c,'master_catalog')
        result,p=step(c,'master_test:iptv_p2p')
        assert result is None and 'processamento' in p['text']
        assert c.execute('SELECT count(*) FROM master_trials').fetchone()[0]==1


def test_revocation_cancels_queued_master_generation_before_external_call(monkeypatch):
    calls=supplier_mock(monkeypatch)
    with db() as c:
        enable(c);step(c,'master_catalog');result,_=step(c,'master_test:iptv_p2p')
        c.execute('UPDATE settings SET value="" WHERE key="master_whatsapp_phones"')
    generate(result['trial_id'],result['channel'],result['peer'],master=True)
    assert not calls
    with db() as c:
        assert c.execute('SELECT status FROM master_trials').fetchone()[0]=='cancelled'
        assert step(c,'master_catalog')[0] is None


def test_master_timeout_history_stays_separate_from_customer_tickets(monkeypatch):
    calls=supplier_mock(monkeypatch,fail=True)
    with db() as c:
        enable(c);step(c,'master_catalog');result,_=step(c,'master_test:iptv_p2p')
    generate(result['trial_id'],result['channel'],result['peer'],master=True)
    with db() as c:
        assert c.execute('SELECT status FROM master_trials').fetchone()[0]=='review'
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM tickets').fetchone()[0]==0
        step(c,'master_catalog');result,_=step(c,'master_test:iptv_p2p')
        assert result
    assert len(calls)==1


def test_master_can_resume_own_conversation_after_human_pause():
    with db() as c:
        enable(c);step(c,'home')
        c.execute('UPDATE conversations SET paused=1')
        _,p=step(c,text='/master')
        assert 'Área Master' in p['text']
        assert c.execute('SELECT paused FROM conversations').fetchone()[0]==0


def test_master_registry_requires_panel_authentication_and_csrf():
    with TestClient(app) as client:
        assert client.put('/api/config/settings',json={'master_enabled':'true'}).status_code in [401,403]
        assert client.get('/api/ui/master-trials').status_code==401
    with admin() as client:
        assert client.put('/api/config/settings',json={'master_enabled':'true','master_whatsapp_phones':'+55 (11) 97777-4444','master_telegram_ids':TG}).status_code==200
        s=client.get('/api/config/settings').json()
        assert s['master_whatsapp_phones']==PHONE and s['master_telegram_ids']==TG
        assert client.put('/api/config/settings',json={'master_telegram_ids':'@fake'}).status_code==400
        assert client.get('/api/ui/master-trials').headers['cache-control']=='no-store'
        client.headers.pop('X-CSRF-Token')
        assert client.put('/api/config/settings',json={'master_enabled':'false'}).status_code==403


def test_internal_api_dispatches_master_job_and_does_not_grant_panel_session(monkeypatch):
    calls=supplier_mock(monkeypatch)
    with db() as c:enable(c)
    with TestClient(app) as client:
        headers={'Authorization':'Bearer '+WORKER_TOKEN}
        for i,action in enumerate(['master_home','master_catalog','master_test:iptv_p2p']):
            r=client.post('/internal/events',headers=headers,json={'channel':'telegram','peer':TG,'event_id':'master-api:'+str(i),'action':action})
            assert r.status_code==200
        assert len(calls)==1
        assert not client.cookies.get('shelby_session')
        assert client.get('/api/config/settings').status_code==401
    with db() as c:
        assert c.execute('SELECT status FROM master_trials').fetchone()[0]=='generated'
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==0


def test_numeric_fallback_after_master_reply_opens_fresh_catalog(monkeypatch):
    supplier_mock(monkeypatch)
    with db() as c:
        enable(c);step(c,'master_catalog');result,_=step(c,'master_test:iptv_p2p')
    generate(result['trial_id'],result['channel'],result['peer'],master=True)
    with db() as c:
        _,p=step(c,text='1')
        assert any(a.startswith('master_test:') for a,_ in p['options'])


def test_revocation_during_request_prevents_master_access_data_delivery(monkeypatch):
    class Supplier:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def request(self,method,url):
            with db() as c:c.execute('UPDATE settings SET value="false" WHERE key="master_enabled"')
            return httpx.Response(200,text='Usuário: PRIVATEDEMO\nSenha: PRIVATEPASS',request=httpx.Request(method,url))
    monkeypatch.setattr('app.provider.httpx.Client',Supplier)
    with db() as c:
        enable(c);step(c,'master_catalog');result,_=step(c,'master_test:iptv_p2p')
    generate(result['trial_id'],result['channel'],result['peer'],master=True)
    with db() as c:
        assert c.execute('SELECT status FROM master_trials').fetchone()[0]=='generated'
        assert 'PRIVATEPASS' not in str([tuple(r) for r in c.execute('SELECT payload FROM outbox')])


def test_master_can_validate_configured_links_while_public_trials_are_disabled():
    with db() as c:
        enable(c)
        c.execute('UPDATE settings SET value="false" WHERE key="trials_enabled"')
        step(c,'master_catalog');result,_=step(c,'master_test:iptv_p2p')
        assert result['master_trial']
        c.execute('UPDATE settings SET value="false" WHERE key="master_enabled"')
        _,p=step(c,'home')
        assert 'master_home' not in dict(p['options'])


def test_restart_marks_interrupted_master_jobs_unconfirmed_without_retry():
    with db() as c:
        enable(c);step(c,'master_catalog');result,_=step(c,'master_test:iptv_p2p')
    with TestClient(app):pass
    with db() as c:
        row=c.execute('SELECT status,detail FROM master_trials').fetchone()
        assert row['status']=='review' and row['detail']=='restart_no_confirmation'


@pytest.mark.parametrize('value,expected',[
    ('5562988887777','5562988887777'),
    ('+55 (62) 98888-7777','5562988887777'),
    ('+55\u00a062 98888.7777\n+55 (11) 97777-4444','5562988887777\n5511977774444'),
    ('\u200b５５６２９８８８８７７７７','5562988887777'),
])
def test_master_whatsapp_accepts_formatting_and_normalizes(value,expected):
    assert canonical_contacts(value,'whatsapp')==expected


@pytest.mark.parametrize('value,expected',[
    ('123456789','123456789'),
    ('+123 456 789','123456789'),
    ('123.456.789\n987654321','123456789\n987654321'),
    ('\ufeff１２３４５６７８９','123456789'),
])
def test_master_telegram_accepts_formatting_and_normalizes(value,expected):
    assert canonical_contacts(value,'telegram')==expected


@pytest.mark.parametrize('channel,value,field',[
    ('whatsapp','55119999','WhatsApp, linha 1'),
    ('whatsapp','+55 (11) 97777-4444\nabc','WhatsApp, linha 2'),
    ('telegram','@owner','Telegram, linha 1'),
    ('telegram','123456789\n-1001234567','Telegram, linha 2'),
])
def test_master_contact_errors_identify_field_and_line(channel,value,field):
    with pytest.raises(ValueError,match=field):
        canonical_contacts(value,channel)
