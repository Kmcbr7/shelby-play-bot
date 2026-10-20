import json
import httpx
import pytest
from app.db import db
from app.provider import parse_response,generate
from app.provider_returns import inspect_body,capture
from app.provider_checks import supplier_error
from test_provider_diagnostics import cfg
from test_panel_v2 import admin
from test_flow_v227 import reserve_direct

@pytest.mark.parametrize('mode',['text','json'])
def test_reply_envelope_delivers_only_valid_access(mode):
    message='✅ *Usuário:* DEMO_REPLY\n✅ *Senha:* PASS_REPLY\n🗓️ *Vencimento:* 17/10/2026 05:16:31\nDNS XCIPTV: http://iptv.example.invalid:80'
    body={'reply':message}
    text,expiry=parse_response(json.dumps(body) if mode=='text' else body,mode,cfg())
    assert text.startswith('✅ Usuário: DEMO_REPLY') and '"reply"' not in text
    assert expiry.startswith('2026-10-17T05:16:31') and 'DNS XCIPTV: http://iptv.example.invalid:80' in text

@pytest.mark.parametrize('reply',['ID do plano inválido','Não autorizado',''])
def test_error_reply_never_becomes_credentials(reply):
    with pytest.raises(ValueError):parse_response(json.dumps({'reply':reply}),'text',cfg())


def test_http_error_with_access_looking_text_is_not_recognized():
    r=inspect_body('Usuário: DEMO\nSenha: SECRET','text',cfg(),http_status=400)
    assert not r['recognized'] and 'HTTP 400' in r['suggestion']


def test_saved_invalid_plan_has_safe_explanation_without_new_request():
    capture(httpx.Response(400,json={'reply':'ID do plano inválido'}),55,True,None)
    with db() as c:rid=c.execute('SELECT id FROM provider_returns').fetchone()[0]
    with admin() as client:
        r=client.post(f'/api/config/provider-returns/{rid}/analyze',json={}).json()
        assert r['provider_error']=='provider_invalid_plan' and not r['recognized']
        assert r['structure']=={'reply':'string'}
        assert 'Texto/JSON não corrige' in r['suggestion']
    with db() as c:assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0


def test_generator_reports_invalid_plan_and_calls_exact_link_once(monkeypatch):
    with db() as c:
        reserved=reserve_direct(c)
        c.execute('INSERT OR REPLACE INTO settings VALUES("provider_success_regex",?)',(cfg()['success_regex'],))
        c.execute('INSERT OR REPLACE INTO settings VALUES("provider_response","text")')
        from app.security import decrypt
        kind=c.execute('SELECT kind FROM trials WHERE id=?',(reserved[0],)).fetchone()[0]
        original=decrypt(c.execute('SELECT value FROM settings WHERE key=?',('trial_url_'+kind,)).fetchone()[0])
    calls=[]
    class Client:
        def __init__(self,*a,**kw):pass
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def request(self,method,url):
            calls.append(url)
            return httpx.Response(400,json={'reply':'ID do plano inválido'},request=httpx.Request(method,url))
    monkeypatch.setattr('app.provider.httpx.Client',Client)
    generate(*reserved)
    with db() as c:
        assert c.execute('SELECT status FROM trials').fetchone()[0]=='review'
        assert c.execute('SELECT detail FROM trial_attempts').fetchone()[0]=='provider_invalid_plan'
    assert calls==[original]
