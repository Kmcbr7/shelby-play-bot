import json
import os
import re
import pytest
import httpx
from cryptography.fernet import Fernet
from app.db import db
from app.security import encrypt
from app.provider_checks import prepare,load_config,PreflightError,local_diagnostics
from app.provider import parse_response,generate
from app.trial_catalog import TRIAL_CATALOG
from test_panel_v2 import admin
from test_flow_v227 import reserve_direct


def cfg():
    return dict(success_regex=r'Usuário:\s*\S+',expiry_regex=r'Vencimento:\s*([^\n]+)',expiry_format='%d/%m/%Y %H:%M:%S',user_field='username',password_field='password',message_field='message',expiry_field='expires_at')


@pytest.fixture(autouse=True)
def isolated_provider_settings(monkeypatch):
    for key in ("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","http_proxy","https_proxy","all_proxy"):
        monkeypatch.delenv(key,raising=False)
    with db() as c:
        saved=dict(c.execute("SELECT key,value FROM settings WHERE key LIKE 'provider_%'").fetchall())
        defaults={**{'provider_'+k:v for k,v in cfg().items()},'provider_response':'text','provider_method':'GET'}
        c.executemany('INSERT OR REPLACE INTO settings VALUES(?,?)',defaults.items())
    yield
    with db() as c:
        c.execute("DELETE FROM settings WHERE key LIKE 'provider_%'")
        c.executemany('INSERT INTO settings VALUES(?,?)',saved.items())


@pytest.mark.parametrize('changes,mode,method,code',[
    ({},'text','PATCH','invalid_method'),({},'yaml','GET','invalid_format'),
    ({'success_regex':''},'text','GET','missing_success_pattern'),
    ({'success_regex':'['},'text','GET','invalid_success_regex'),
    ({'expiry_regex':'['},'text','GET','invalid_expiry_regex'),
    ({'expiry_regex':'Vencimento'},'text','GET','invalid_expiry_regex'),
    ({'user_field':''},'json','GET','missing_json_fields'),
])
def test_preflight_errors_are_specific_and_never_echo_url(changes,mode,method,code):
    data={**cfg(),**changes}
    with pytest.raises(PreflightError) as exc:prepare(encrypt('https://prpainel.online/api/chatbot/PRIVATE_TOKEN'),data,mode,method)
    assert exc.value.code==code and 'PRIVATE_TOKEN' not in str(exc.value)


@pytest.mark.parametrize('url',['http://prpainel.online/api/chatbot/PRIVATE','https://wrong.example/api/chatbot/PRIVATE','https://prpainel.online/other/PRIVATE','https://prpainel.online/api/chatbot/PRIVATE token'])
def test_invalid_endpoint_is_detected_before_request(url):
    with pytest.raises(PreflightError) as exc:prepare(encrypt(url),cfg(),'text','GET')
    assert exc.value.code=='invalid_endpoint'


def test_missing_or_unreadable_links_are_distinct(monkeypatch):
    for secret,code in [('', 'missing_link'),('invalid-value','link_decryption_failed')]:
        with pytest.raises(PreflightError) as exc:prepare(secret,cfg(),'text','GET')
        assert exc.value.code==code
    secret=encrypt('https://prpainel.online/api/chatbot/PRIVATE')
    monkeypatch.delenv('ENCRYPTION_KEY')
    with pytest.raises(PreflightError) as exc:prepare(secret,cfg(),'text','GET')
    assert exc.value.code=='missing_encryption_key'


def test_diagnostics_read_only_detects_wrong_key_and_no_external_request(monkeypatch):
    requests=[]
    def forbidden(*args,**kwargs):requests.append(1);raise AssertionError('Nenhuma requisição permitida')
    monkeypatch.setattr(httpx.Client,'request',forbidden)
    with db() as c:
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('trial_url_adult',encrypt('https://prpainel.online/api/chatbot/PRIVATE')))
        d=local_diagnostics(c,TRIAL_CATALOG)
        assert next(m for m in d['modalities'] if m['id']=='adult')['ready'],json.dumps(d)
        assert d['external_request_sent'] is False
        monkeypatch.setenv('ENCRYPTION_KEY',Fernet.generate_key().decode())
        d=local_diagnostics(c,TRIAL_CATALOG)
        item=next(m for m in d['modalities'] if m['id']=='adult')
        assert item['problem']['code']=='link_decryption_failed'
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM master_trials').fetchone()[0]==0
        assert 'PRIVATE' not in json.dumps(d)
    assert not requests


@pytest.mark.parametrize('exception,code',[(FileNotFoundError('PRIVATE_PATH'),'http_tls_configuration'),(ImportError('PRIVATE_MODULE'),'http_missing_dependency'),(ValueError('PRIVATE_PROXY'),'http_proxy_or_tls_configuration')])
def test_runtime_diagnostic_distinguishes_local_initialization_errors(monkeypatch,exception,code):
    with db() as c:
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('trial_url_pixelp2',encrypt('https://prpainel.online/api/chatbot/PRIVATE')))
        def unavailable(*args,**kwargs):raise exception
        monkeypatch.setattr('app.provider_checks.httpx.Client',unavailable)
        report=local_diagnostics(c,TRIAL_CATALOG)
        assert report['runtime_error']['code']==code
        assert 'PRIVATE' not in json.dumps(report)


def test_full_supplier_message_preserves_credentials_dates_dns_and_apps():
    # Exemplo sintético no formato enviado pelo proprietário; sem credenciais reais.
    text='''✅ *Usuário:* DEMO_USER_229
✅ *Senha:* DEMO_PASS_229
📦 *Plano:* ⚡3 MESES COMPLETO S/ ADULTO
🗓️ *Criado em:* 04/10/2026 15:05:40
🗓️ *Vencimento:* 04/01/2027 18:05:39
📶 *Conexões:* 2
🟠 *DNS SMARTERS:*
 http://iptv.example.invalid:80
🟠 *DNS XCIPTV / BLINK / OUTROS:*
 http://player.example.invalid
🤝 *APLICATIVOS ANDROID* 🤝
*Power Smarters V3*
Disponível também na GOOGLE PLAY STORE: https://play.google.com/store/apps/details?id=demo.player
Código Downloader - 1234567
*Magictv Player* - Disponível Google play store e loja amazon fire sticke
Basta colocar usuário e senha.
Equipe Power'''
    clean,expires=parse_response(text,'text',cfg())
    for expected in ['DEMO_USER_229','DEMO_PASS_229','3 MESES COMPLETO S/ ADULTO','Conexões: 2','DNS XCIPTV','http://iptv.example.invalid:80','http://player.example.invalid','https://play.google.com/store/apps/details?id=demo.player','Código Downloader - 1234567','Magictv Player']:
        assert expected in clean
    assert expires.startswith('2027-01-04T18:05:39')
    assert 'Equipe Shelby Systems' in clean and '*' not in clean
    assert parse_response({'message':text},'json',cfg())==(clean,expires)


def test_html_line_breaks_and_optional_expiry_never_destroy_access():
    text,expiry=parse_response('Usuário: DEMO<br>Senha: PASS<br>DNS XCIPTV: http://iptv.example.invalid','text',{**cfg(),'expiry_regex':''})
    assert 'DEMO\nSenha' in text and 'XCIPTV' in text and expiry==''


def test_private_diagnostic_api_does_not_expose_links_or_free_form_secrets():
    with db() as c:
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('trial_url_adult',encrypt('https://prpainel.online/api/chatbot/PRIVATE_TOKEN')))
        c.execute('INSERT INTO master_trials(channel,peer,kind,status,created,detail) VALUES("telegram","226001","adult","not_generated",1,"PRIVATE_DETAIL")')
    with admin() as client:
        r=client.get('/api/config/provider-diagnostics')
        assert r.status_code==200 and r.headers['cache-control']=='no-store'
        assert 'PRIVATE' not in r.text and 'prpainel.online' not in r.text
        assert r.json()['recent'][0]['code']=='status_recorded'


def test_generation_records_preflight_reason_without_consuming_customer_test(monkeypatch):
    calls=[]
    with db() as c:
        result=reserve_direct(c)
        c.execute('UPDATE settings SET value="" WHERE key="provider_success_regex"')
    def forbidden(*args,**kwargs):calls.append(1);raise AssertionError('Não iniciar HTTP')
    monkeypatch.setattr('app.provider.httpx.Client',forbidden)
    generate(*result)
    with db() as c:
        assert c.execute('SELECT status FROM trials').fetchone()[0]=='not_generated'
        assert c.execute('SELECT detail FROM trial_attempts').fetchone()[0]=='missing_success_pattern'
    assert not calls
