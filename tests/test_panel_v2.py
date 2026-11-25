import time
from contextlib import contextmanager
from datetime import datetime,timedelta
from fastapi.testclient import TestClient
from app.main import app
from app.db import db,init_db
from app.security import hash_password
from app.config import WORKER_TOKEN

@contextmanager
def admin():
    with db() as c:c.execute('INSERT INTO admins(email,password) VALUES(?,?)',('ui@example.com',hash_password('test-password-ui')))
    with TestClient(app) as client:
        assert client.post('/auth/login',headers={'Origin':'http://testserver'},json={'email':'ui@example.com','password':'test-password-ui'}).status_code==200
        client.headers.update({'Origin':'http://testserver','X-CSRF-Token':client.get('/api/session').json()['csrf']})
        yield client

def seed():
    with db() as c:
        future=(datetime.now()+timedelta(days=2)).strftime('%d/%m/%Y %H:%M:%S')
        a=c.execute('INSERT INTO customers(name,phone,ever_client,plan,expires,access) VALUES("Ana","5511999988888",1,"Start",?,"secret-access")',(future,)).lastrowid
        b=c.execute('INSERT INTO customers(name,phone) VALUES("Bruno","5511988877777")').lastrowid
        c.execute('INSERT INTO identities VALUES("whatsapp","ana@c.us",?)',(a,))
        c.execute('INSERT INTO identities VALUES("telegram","123",?)',(a,))
        for status,amount in [('paid',3500),('fulfilled',7000),('review',9000)]:c.execute('INSERT INTO orders(customer_id,channel,peer,amount,status,created) VALUES(?,"whatsapp","ana@c.us",?,?,?)',(a,amount,status,time.time()))
        c.execute('INSERT INTO tickets(customer_id,channel,peer,category,summary,created) VALUES(?,"whatsapp","ana@c.us","Acesso","Não consigo entrar",?)',(a,time.time()))
    return a,b

def test_queries_filters_revenue_and_private_data():
    a,b=seed()
    with db() as c:
        c.executemany('INSERT INTO customers(name,phone) VALUES(?,?)',[(f'Contato {i}',f'5500000{i:05}') for i in range(510)])
    with admin() as client:
        d=client.get('/api/ui/overview').json()
        assert d['active']==1 and d['expiring']==1 and d['revenue']==10500
        assert sum(x['amount'] for x in d['series'])==10500
        assert client.get('/api/ui/list/customers?segment=contacts&offset=500').json()['total']==511
        assert len(client.get('/api/ui/list/customers?segment=contacts&offset=500').json()['items'])==11
        assert client.get('/api/ui/list/customers?status=expiring').json()['total']==1
        assert client.get('/api/ui/list/customers?q=Ana').json()['total']==1
        assert any(x['page']=='orders' for x in client.get('/api/ui/search?q=Ana').json()['items'])
        assert 'secret-access' not in client.get(f'/api/ui/customer/{a}').text
        assert client.get('/api/ui/list/not_a_table').status_code==404
        assert client.get('/api/ui/list/orders?start=bad').status_code==422
        assert client.get('/api/ui/list/customers?q=%25').json()['total']==0
        n=client.get('/api/ui/notifications').json();assert n['unread']==3
        assert client.post('/api/ui/notifications/read',json={'keys':[x['key'] for x in n['items']]}).status_code==200
        assert client.get('/api/ui/notifications').json()['unread']==0

def test_reports_require_admin_and_return_period_metrics():
    a,b=seed()
    with db() as c:
        now=time.time()
        c.execute('INSERT INTO orders(customer_id,channel,peer,amount,status,purpose,created) VALUES(?,"whatsapp","ana@c.us",12000,"paid","renewal",?)',(a,now))
    with TestClient(app) as public:
        assert public.get('/api/ui/reports').status_code==401
    with admin() as client:
        report=client.get('/api/ui/reports',params={'start':time.time()-86400,'end':time.time()+60})
        assert report.status_code==200
        data=report.json()
        assert data['orders']['confirmed'] >= 1
        assert data['orders']['renewals'] >= 1
        assert data['orders']['revenue'] >= 12000
        assert data['customers']['new'] >= 1

def test_ticket_sla_alert_is_idempotent_and_internal_only():
    from app.maintenance import send_ticket_sla_alerts
    a,b=seed()
    with db() as c:
        old=time.time()-1800
        c.execute('UPDATE tickets SET created=? WHERE customer_id=?',(old,a))
        c.commit()
        assert send_ticket_sla_alerts(now=time.time()) == 1
        assert send_ticket_sla_alerts(now=time.time()) == 0
        assert c.execute('SELECT count(*) FROM audit WHERE action="ticket_sla_alert"').fetchone()[0] == 1
        assert c.execute('SELECT count(*) FROM outbox').fetchone()[0] == 0

def test_marketing_optin_is_per_channel_and_never_sends():
    a,b=seed()
    with admin() as client:
        preview={'channel':'whatsapp','audience':'active'}
        assert client.post('/api/ui/marketing/preview',json=preview).json()['eligible']==0
        body={'customer_id':a,'channel':'whatsapp','status':'opted_in','source':'Autorizou em chat de 11/10/2026','confirmed':False}
        assert client.post('/api/ui/marketing/consents',json=body).status_code==422
        body['confirmed']=True;assert client.post('/api/ui/marketing/consents',json=body).status_code==200
        assert client.post('/api/ui/marketing/preview',json=preview).json()['eligible']==1
        assert client.post('/api/ui/marketing/preview',json={'channel':'telegram'}).json()['eligible']==0
        body['customer_id']=b;assert client.post('/api/ui/marketing/consents',json=body).status_code==200
        assert client.post('/api/ui/marketing/preview',json={'channel':'whatsapp'}).json()['without_channel']==1
        campaign={'title':'Novidades Shelby','channel':'whatsapp','audience':'active','content':'Confira nossas novidades. Para não receber promoções, envie SAIR.'}
        r=client.post('/api/ui/marketing/campaigns',json=campaign);assert r.status_code==200
        cid=r.json()['id'];assert client.put(f'/api/ui/marketing/campaigns/{cid}',json=campaign).status_code==200
        assert client.post(f'/api/ui/marketing/campaigns/{cid}/archive',json={}).status_code==200
        assert client.put(f'/api/ui/marketing/campaigns/{cid}',json=campaign).status_code==404
        assert client.get('/api/ui/marketing').json()['drafts']==0
        assert client.post('/api/ui/marketing/send',json={}).status_code==404
        with db() as c:assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
        # Descadastro continua sendo captado com o atendimento pausado.
        assert client.post('/api/ui/services/whatsapp/attendance',json={'active':False}).status_code==200
        r=client.post('/internal/events',headers={'Authorization':'Bearer '+WORKER_TOKEN},json={'channel':'whatsapp','peer':'ana@c.us','event_id':'optout-one','text':'SAIR'})
        assert r.json()['marketing_opted_out']
        client.post('/internal/events',headers={'Authorization':'Bearer '+WORKER_TOKEN},json={'channel':'whatsapp','peer':'ana@c.us','event_id':'optout-one','text':'SAIR'})
        with db() as c:assert c.execute('SELECT count(*) FROM audit WHERE action="marketing_optout"').fetchone()[0]==1
        assert client.post('/api/ui/marketing/preview',json=preview).json()['eligible']==0
        assert client.get('/api/ui/services').json()['channels'][0]['attendance']==0
        with db() as c:assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
        init_db() # Migração repetida não apaga dados.
        assert client.get('/api/ui/marketing').json()['campaign_total']==1

def test_new_routes_require_authentication_and_csrf():
    with TestClient(app) as client:
        for url in ['/api/ui/marketing','/api/ui/overview','/api/ui/services']:
            assert client.get(url).status_code==401
    with admin() as client:
        client.headers.pop('X-CSRF-Token')
        assert client.post('/api/ui/services/whatsapp/attendance',json={'active':False}).status_code==403


def test_clients_and_contacts_are_separate_without_losing_history():
    a,b=seed()
    with db() as c:
        c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,"family","expired",?)',(b,time.time()))
        c.execute('INSERT INTO customers(name,phone,ever_client,expires) VALUES("Ex-cliente","5511977776666",1,"2020-01-01")')
    with admin() as client:
        clients=client.get('/api/ui/list/customers').json()
        contacts=client.get('/api/ui/list/customers?segment=contacts').json()
        assert clients['total']==2 and {r['id'] for r in clients['items']} != {b}
        assert contacts['total']==1 and contacts['items'][0]['id']==b
        assert client.get('/api/ui/list/customers?segment=contacts&status=trial').json()['total']==1
        assert client.get('/api/ui/list/customers?segment=contacts&status=no_trial').json()['total']==0
        assert client.get('/api/ui/list/customers?segment=clients&status=expired').json()['total']==1
        overview=client.get('/api/ui/overview').json()
        assert overview['customers']==2 and b not in [r['id'] for r in overview['recent']]
        assert client.post(f'/api/ui/customer/{b}/archive',json={'archived':True}).status_code==200
        assert client.get('/api/ui/list/customers?segment=contacts').json()['total']==0
        assert client.get('/api/ui/list/customers?segment=contacts&status=archived').json()['total']==1
        assert client.post(f'/api/ui/customer/{b}/archive',json={'archived':False}).status_code==200
        detail=client.get(f'/api/ui/customer/{b}').json()
        assert len(detail['trials'])==1 and detail['customer']['ever_client']==0
        # Confirmação administrativa de contratação move o cadastro, mantendo teste único.
        payload={'name':'Bruno','phone':'5511988877777','ever_client':True}
        assert client.put(f'/api/customers/{b}',json=payload).status_code==200
        assert client.get('/api/ui/list/customers?segment=contacts').json()['total']==0
        assert client.get('/api/ui/list/customers').json()['total']==3
        payload['ever_client']=False
        assert client.put(f'/api/customers/{b}',json=payload).status_code==200
        assert client.get(f'/api/ui/customer/{b}').json()['customer']['ever_client']==1
        with db() as c:assert c.execute('SELECT count(*) FROM trials WHERE customer_id=?',(b,)).fetchone()[0]==1
        assert client.get('/api/ui/list/customers?segment=invalid').status_code==422


def test_own_keys_format_encryption_rotation_revocation_and_unlimited_admin():
    import re
    from app.security import decrypt
    with db() as c:c.execute("DELETE FROM settings WHERE key IN ('own_bridge_app_key','own_bridge_auth_key')")
    with admin() as client:
        endpoint='/api/integrations/own-keys'
        data={'confirm_rotate':True}
        response=client.post(endpoint+'/generate',json=data)
        assert response.status_code==200 and response.headers['cache-control']=='no-store'
        keys=response.json()
        assert re.fullmatch(r'[1-9][0-9]{11}',keys['app_key'])
        assert re.fullmatch(r'[A-Za-z0-9_-]{32}',keys['auth_key'])
        assert 'shelby' not in keys['app_key'] and not keys['auth_key'].startswith('shelby_')
        status=client.get(endpoint).json()
        assert status['configured'] and status['inbound_api_enabled'] is False
        assert keys['auth_key'] not in client.get('/api/config/settings').text
        with db() as c:
            stored=c.execute("SELECT value FROM settings WHERE key='own_bridge_auth_key'").fetchone()[0]
            assert stored!=keys['auth_key'] and decrypt(stored)==keys['auth_key']
            assert not any(keys['auth_key'] in str(tuple(r)) for r in c.execute('SELECT * FROM audit'))
        assert client.post(endpoint+'/generate',json=data).status_code==409
        assert client.post(endpoint+'/reveal',json={}).json()['auth_key']==keys['auth_key']
        rotated=client.post(endpoint+'/generate',json={**data,'rotate':True}).json()
        assert rotated['app_key']!=keys['app_key'] and rotated['auth_key']!=keys['auth_key']
        assert client.post(endpoint+'/revoke',json={'confirmed':False}).status_code==400
        assert client.get(endpoint).json()['configured']
        assert client.post(endpoint+'/revoke',json={'confirmed':True}).status_code==200
        assert not client.get(endpoint).json()['configured']
        assert client.post(endpoint+'/reveal',json={}).status_code==404
        for _ in range(15):assert client.post(endpoint+'/reveal',json={}).status_code==404
        assert client.post(endpoint+'/generate',json=data).status_code==200
        client.headers.pop('X-CSRF-Token')
        assert client.post(endpoint+'/generate',json=data).status_code==403
    # As chaves próprias não substituem sessão administrativa nem Bearer do worker.
    with TestClient(app) as external:
        external.headers.update({'Origin':'http://testserver','X-App-Key':rotated['app_key'],'X-Auth-Key':rotated['auth_key']})
        assert external.get('/api/config/settings').status_code==401
        assert external.post('/api/integrations/own-keys/reveal',json={}).status_code==401
        assert external.get('/internal/outbox/whatsapp').status_code==401


def test_nine_trial_links_and_legacy_are_private_persistent_and_independently_managed():
    from app.security import decrypt,encrypt
    from app.trial_catalog import KINDS
    assert len(KINDS)==10
    with db() as c:
        for k in KINDS:c.execute('DELETE FROM settings WHERE key=?',('trial_url_'+k,))
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('trial_url_family',encrypt('https://prpainel.online/api/chatbot/old-family')))
    with admin() as client:
        s=client.get('/api/config/settings').json()
        assert len(s['trial_catalog'])==9 and s['urls_configured']['family']
        values={'trial_url_'+k:'https://prpainel.online/api/chatbot/test-'+k for k in KINDS}
        assert client.put('/api/config/settings',json=values).status_code==200
        assert all(client.get('/api/config/settings').json()['urls_configured'].values())
        assert 'https://prpainel.online/api/chatbot/test-' not in client.get('/api/config/settings').text
        with db() as c:
            for key,value in values.items():
                stored=c.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()[0]
                assert stored!=value and decrypt(stored)==value
            assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==0
            assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
        assert client.put('/api/config/settings',json={k:'' for k in values}).status_code==200
        for kind in KINDS:
            r=client.post('/api/config/trial-links/'+kind+'/reveal',json={})
            assert r.status_code==200 and r.json()['url']==values['trial_url_'+kind]
            assert r.headers['cache-control']=='no-store'
        assert client.put('/api/config/settings',json={'trial_url_music':'https://invalid.example/api/chatbot/test'}).status_code==400
        assert client.post('/api/config/trial-links/music/remove',json={'confirmed':False}).status_code==400
        assert client.post('/api/config/trial-links/music/remove',json={'confirmed':True}).status_code==200
        assert not client.get('/api/config/settings').json()['urls_configured']['music']
        assert client.get('/api/config/settings').json()['urls_configured']['family']
        assert client.post('/api/config/trial-links/music/reveal',json={}).status_code==404
        assert client.post('/api/config/trial-links/bad/reveal',json={}).status_code==404
        with db() as c:
            assert 'https://prpainel.online' not in str([tuple(r) for r in c.execute('SELECT * FROM audit')])
        client.headers.pop('X-CSRF-Token')
        assert client.post('/api/config/trial-links/family/reveal',json={}).status_code==403
        assert client.post('/api/config/trial-links/family/remove',json={'confirmed':True}).status_code==403
    with TestClient(app) as public:
        assert public.post('/api/config/trial-links/family/reveal',headers={'Origin':'http://testserver'},json={}).status_code==401
