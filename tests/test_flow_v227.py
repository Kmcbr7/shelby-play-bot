"""Teste direto, distinção de falhas e conferência sem apagar histórico."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest
from app.db import db
from app.provider import generate
from app.security import encrypt
from test_flow_v226 import step,configure,find_mode
from test_panel_v2 import admin


def prepare_direct(c,device='mobile',channel='telegram'):
    aid=configure(c)
    step(c,'home',channel=channel)
    _,p=step(c,'trial_start',channel=channel)
    assert p['options'][0][0]=='trialdevice:tv'
    assert 'plano' not in p['text'].lower()
    step(c,'trialdevice:'+device,channel=channel)
    step(c,'brand:Samsung' if device=='tv' else 'platform:Android',channel=channel)
    step(c,'have_app',channel=channel)
    step(c,'trialapp:'+str(aid),channel=channel)
    _,p=step(c,'app_ready',channel=channel)
    return p


def reserve_direct(c,kind='pixelp2',channel='telegram'):
    p=prepare_direct(c,channel=channel)
    find_mode(c,kind,p,channel)
    step(c,'test:'+kind,channel=channel)
    step(c,text='maria@example.com',channel=channel)
    result,_=step(c,'profile_confirm',channel=channel)
    assert result
    return result


@pytest.mark.parametrize('channel',['whatsapp','telegram'])
def test_direct_trial_without_plan_and_purchase_afterwards(channel):
    with db() as c:
        result=reserve_direct(c,channel=channel)
        assert c.execute('SELECT plan_id FROM trials').fetchone()[0] is None
        assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==0
        _,p=step(c,'trial_contract',channel=channel)
        assert 'Escolha o plano' in p['text']
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==1


@pytest.mark.parametrize('status',['review','reserved','requesting','generated','expired'])
def test_existing_trial_status_is_accurate_and_never_unblocks_automatically(status):
    with db() as c:
        configure(c);step(c,'home')
        cid=c.execute('SELECT id FROM customers').fetchone()[0]
        c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,?,?,?)',(cid,'pixelp2',status,time.time()))
        result,p=step(c,'trial_start')
        assert result is None and not any(a.startswith('trialdevice:') for a,_ in p['options'])
        if status in ['review','reserved','requesting']:
            assert 'confirmação' in p['text']
            assert 'você já usou' not in p['text'].lower()
            assert 'dados de acesso recebidos' not in p['text']
        step(c,'trial_status')
        assert c.execute('SELECT status FROM trials').fetchone()[0]==status
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==1


def test_review_reconciliation_and_archive_keep_history_then_allow_only_first_generated_test():
    with db() as c:
        configure(c);step(c,'home')
        cid=c.execute('SELECT id FROM customers').fetchone()[0]
        tid=c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,"pixelp2","review",?)',(cid,time.time())).lastrowid
        step(c,'trial_review')
        assert c.execute('SELECT paused FROM conversations').fetchone()[0]==1
    with admin() as client:
        path=f'/api/ui/trial/{tid}/manage'
        assert client.post(path,json={'action':'not_generated'}).status_code==422
        assert client.post(path,json={'action':'archive','confirmed':True}).status_code==409
        assert client.post(path,json={'action':'not_generated','confirmed_no_generation':True,'reason':'Consultei o fornecedor: nenhum acesso criado.'}).status_code==200
        assert client.get(f'/api/ui/trial/{tid}').json()['attempts'][0]['status']=='not_generated'
        assert client.post(path,json={'action':'archive','confirmed':True}).status_code==200
        assert client.get('/api/ui/list/trials').json()['total']==0
        assert client.get('/api/ui/list/trials?status=archived').json()['total']==1
        with db() as c:
            assert c.execute('SELECT paused FROM conversations').fetchone()[0]==0
            result=reserve_direct(c,channel='whatsapp')
            assert result[0]==tid
            assert c.execute('SELECT archived FROM trials').fetchone()[0]==0
            assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==1
            assert c.execute('SELECT count(*) FROM trial_attempts').fetchone()[0]==1
            c.execute('UPDATE trials SET status="generated",response=?',(encrypt('Usuário: demo; Senha: demo'),))
        assert client.post(path,json={'action':'not_generated','confirmed_no_generation':True,'reason':'Não autorizar novo teste depois de gerar.'}).status_code==409
        assert client.post(path,json={'action':'archive','confirmed':True}).status_code==409
        with db() as c:
            result,p=step(c,'trial_start')
            assert result is None and 'dados de acesso recebidos' in p['text']


def test_bad_configuration_before_dispatch_preserves_test_and_makes_no_external_request(monkeypatch):
    def forbidden(*args,**kwargs):raise AssertionError('Não deveria iniciar HTTP')
    monkeypatch.setattr('app.provider.httpx.Client',forbidden)
    with db() as c:
        result=reserve_direct(c)
        c.execute('UPDATE settings SET value="invalid-encrypted-value" WHERE key="trial_url_pixelp2"')
    generate(*result)
    with db() as c:
        assert c.execute('SELECT status FROM trials').fetchone()[0]=='not_generated'
        assert c.execute('SELECT detail FROM trial_attempts').fetchone()[0]=='link_decryption_failed'
        # O link corrigido recupera a mesma solicitação; não cria outro histórico de cliente.
        c.execute('UPDATE settings SET value=? WHERE key="trial_url_pixelp2"',(encrypt('https://prpainel.online/api/chatbot/fake-pixelp2'),))
        _,p=step(c,'trial_start',channel='telegram')
        assert p['options'][0][0]=='trialdevice:tv'


@pytest.mark.parametrize('response_kind',['timeout','unknown_response','http_error'])
def test_dispatched_unknown_generation_never_automatically_retries(response_kind,monkeypatch):
    calls=[]
    class Supplier:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def request(self,method,url):
            calls.append(url)
            if response_kind=='timeout':raise httpx.ReadTimeout('Simulado')
            return httpx.Response(500 if response_kind=='http_error' else 200,text='Resposta não reconhecida',request=httpx.Request(method,url))
    monkeypatch.setattr('app.provider.httpx.Client',Supplier)
    with db() as c:result=reserve_direct(c)
    generate(*result);generate(*result)
    assert len(calls)==1
    with db() as c:
        assert c.execute('SELECT status FROM trials').fetchone()[0]=='review'
        assert c.execute('SELECT count(*) FROM trial_attempts').fetchone()[0]==1
        _,p=step(c,'trial_start',channel='telegram')
        assert 'sem confirmação' in p['text']
        assert not any(a.startswith('trialdevice:') for a,_ in p['options'])


def test_concurrent_workers_dispatch_only_once(monkeypatch):
    calls=[]
    class Supplier:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def request(self,method,url):
            calls.append(1)
            return httpx.Response(200,text='Usuário: DEMO\nSenha: TESTE',request=httpx.Request(method,url))
    monkeypatch.setattr('app.provider.httpx.Client',Supplier)
    with db() as c:result=reserve_direct(c)
    with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(lambda _:generate(*result),range(4)))
    assert len(calls)==1
    with db() as c:
        assert c.execute('SELECT status FROM trials').fetchone()[0]=='generated'
        assert c.execute('SELECT count(*) FROM trial_attempts').fetchone()[0]==1


def test_customer_history_still_blocks_test_even_with_non_generated_attempt():
    with db() as c:
        configure(c);step(c,'home')
        cid=c.execute('SELECT id FROM customers').fetchone()[0]
        c.execute('UPDATE customers SET ever_client=1')
        tid=c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,"pixelp2","review",?)',(cid,time.time())).lastrowid
    with admin() as client:
        assert client.post(f'/api/ui/trial/{tid}/manage',json={'action':'not_generated','confirmed_no_generation':True,'reason':'Cliente antigo deve permanecer bloqueado.'}).status_code==409
    with db() as c:
        _,p=step(c,'trial_start')
        assert 'já é ou já foi cliente' in p['text']


def test_cleanup_only_archives_confirmed_non_generated_records():
    with db() as c:
        for index,status in enumerate(['not_generated','review','generated','requesting']):
            cid=c.execute('INSERT INTO customers(name,phone) VALUES(?,?)',('Pessoa '+str(index),'55119000000'+str(index))).lastrowid
            c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,?,?,?)',(cid,'pixelp2',status,time.time()))
    with admin() as client:
        assert client.post('/api/ui/trials/archive-not-generated',json={}).status_code==422
        assert client.post('/api/ui/trials/archive-not-generated',json={'confirmed':True}).json()['archived']==1
        assert client.get('/api/ui/list/trials').json()['total']==3
        assert client.get('/api/ui/list/trials?status=archived').json()['total']==1
        with db() as c:
            assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==4
            assert c.execute('SELECT count(*) FROM trials WHERE archived=1 AND status!="not_generated"').fetchone()[0]==0
