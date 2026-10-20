import json
import time
import httpx
from fastapi.testclient import TestClient
from app.main import app
from app.db import db
from app.security import encrypt,decrypt
from app.provider_returns import capture,inspect_body,MAX_BYTES,purge
from app.provider import generate
from test_provider_diagnostics import cfg
from test_panel_v2 import admin
from test_flow_v227 import reserve_direct


def test_capture_is_encrypted_and_does_not_log_body_or_internal_link():
    response=httpx.Response(200,json={'data':{'message':'Usuário: DEMO_CAPTURE\nSenha: DEMO_SECRET'},'internal':'https://prpainel.online/api/chatbot/PRIVATE'})
    capture(response,81,True,None)
    with db() as c:
        row=c.execute('SELECT * FROM provider_returns').fetchone()
        assert 'DEMO_SECRET' not in row['body']
        assert 'DEMO_SECRET' in decrypt(row['body'])
        assert 'api/chatbot' not in decrypt(row['body']) and 'PRIVATE' not in decrypt(row['body'])
        assert row['media_type']=='application/json' and row['source']=='master'
        assert c.execute('SELECT count(*) FROM audit').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0


def test_analysis_shows_structure_not_values_and_never_marks_unrecognized_as_success():
    secret=json.dumps({'data':{'message':'Usuário: DEMO\nSenha: SECRET'},'PRIVATE_KEY':'PRIVATE_VALUE'})
    result=inspect_body(secret,'text',cfg())
    assert result['detected']=='json' and not result['recognized']
    assert result['structure']['data']['message']=='string'
    assert 'SECRET' not in json.dumps(result) and 'PRIVATE' not in json.dumps(result)
    result=inspect_body('Usuário: DEMO\nSenha: SECRET','text',cfg())
    assert result['recognized'] and 'SECRET' not in json.dumps(result)
    assert not inspect_body('Usuário: DEMO\nSenha: SECRET','text',cfg(),True)['recognized']
    assert not inspect_body('{"success":false,"error":"Não autorizado"}','text',cfg())['recognized']


def test_retention_and_capture_size_are_bounded():
    response=httpx.Response(200,content=b'x'*(MAX_BYTES+100),headers={'content-type':'text/plain'})
    capture(response,1,True,None)
    with db() as c:
        row=c.execute('SELECT * FROM provider_returns').fetchone()
        assert row['truncated']==1 and len(decrypt(row['body']))==MAX_BYTES
        c.execute('UPDATE provider_returns SET created=?',(time.time()-8*86400,))
        purge(c);assert c.execute('SELECT count(*) FROM provider_returns').fetchone()[0]==0
        c.executemany('INSERT INTO provider_returns(source,trial_id,http_status,media_type,byte_count,body,created) VALUES("master",1,200,"text/plain",1,?,?)',[(encrypt('x'),time.time()) for _ in range(105)])
        purge(c);assert c.execute('SELECT count(*) FROM provider_returns').fetchone()[0]==100


def test_private_routes_require_admin_csrf_and_no_store_and_never_request_supplier(monkeypatch):
    capture(httpx.Response(200,json={'message':'Usuário: DEMO\nSenha: SECRET'}),12,True,None)
    with db() as c:rid=c.execute('SELECT id FROM provider_returns').fetchone()[0]
    with TestClient(app) as client:assert client.post(f'/api/config/provider-returns/{rid}/reveal',json={},headers={'Origin':'http://testserver'}).status_code==401
    with admin() as client:
        # Qualquer acesso externo seria um erro: endpoints usam somente o banco.
        def forbidden(*a,**kw):raise AssertionError('Não chamar fornecedor')
        monkeypatch.setattr('app.provider.generate',forbidden)
        csrf=client.headers.pop('X-CSRF-Token')
        assert client.post(f'/api/config/provider-returns/{rid}/reveal',json={}).status_code==403
        client.headers['X-CSRF-Token']=csrf
        result=client.post(f'/api/config/provider-returns/{rid}/analyze',json={})
        assert result.status_code==200 and result.headers['cache-control']=='no-store'
        assert 'SECRET' not in result.text and result.json()['detected']=='json'
        private=client.post(f'/api/config/provider-returns/{rid}/reveal',json={})
        assert 'SECRET' in private.json()['body'] and private.headers['cache-control']=='no-store'
        assert client.delete(f'/api/config/provider-returns/{rid}').status_code==200
        assert client.post(f'/api/config/provider-returns/{rid}/analyze',json={}).status_code==404
    with db() as c:
        assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
        assert all('SECRET' not in str(dict(row)) for row in c.execute('SELECT * FROM audit'))


def test_generation_captures_response_on_same_request_without_retry(monkeypatch):
    with db() as c:
        reserved=reserve_direct(c)
        c.execute('INSERT OR REPLACE INTO settings VALUES("provider_success_regex",?)',(cfg()['success_regex'],))
        c.execute('INSERT OR REPLACE INTO settings VALUES("provider_response","text")')
        c.execute('INSERT OR REPLACE INTO settings VALUES("provider_method","POST")')
    calls=[]
    class Client:
        def __init__(self,*a,**k):pass
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def request(self,method,url):
            calls.append(method)
            return httpx.Response(200,json={'data':{'message':'Usuário: DEMO\nSenha: SECRET'}},request=httpx.Request(method,url))
    monkeypatch.setattr('app.provider.httpx.Client',Client)
    generate(*reserved)
    with db() as c:
        assert c.execute('SELECT status FROM trials').fetchone()[0]=='review'
        row=c.execute('SELECT * FROM provider_returns').fetchone()
        assert row['source']=='client' and row['attempt_id'] is not None and 'SECRET' not in row['body']
    assert calls==['POST']


def test_json_text_is_not_delivered_as_raw_json_and_nested_fields_are_supported():
    import pytest
    from app.provider import parse_response
    body={'data':{'message':'Usuário: DEMO\nSenha: SECRET'}}
    with pytest.raises(ValueError):parse_response(json.dumps(body,ensure_ascii=False),'text',cfg())
    text,_=parse_response(body,'json',{**cfg(),'message_field':'data.message'})
    assert text=='Usuário: DEMO\nSenha: SECRET'
