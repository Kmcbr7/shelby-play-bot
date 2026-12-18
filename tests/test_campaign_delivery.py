import time,json
from contextlib import contextmanager
from datetime import datetime,timedelta
from fastapi.testclient import TestClient
from app.main import app
from app.db import db,queue,init_db
from app.security import hash_password,encrypt
from app.config import WORKER_TOKEN
from app.campaign_delivery import claim,TZ
AUTH={'Authorization':'Bearer '+WORKER_TOKEN}
@contextmanager
def client():
 with db() as c:c.execute('INSERT INTO admins(email,password) VALUES("test@example.com",?)',(hash_password('campaign-test-password'),))
 with TestClient(app) as x:
  x.post('/auth/login',headers={'Origin':'http://testserver'},json={'email':'test@example.com','password':'campaign-test-password'})
  x.headers.update({'Origin':'http://testserver','X-CSRF-Token':x.get('/api/session').json()['csrf']});yield x

def seed():
 with db() as c:
  id=c.execute('INSERT INTO service_accounts(name,channel,purpose,marketing,status,updated,token) VALUES("Marketing","telegram","marketing",1,"connected",?,?)',(time.time(),encrypt('123456:abcdefghijklmnopqrstuvwx'))).lastrowid
  for n in range(3):
   cid=c.execute('INSERT INTO customers(name,phone) VALUES(?,?)',('Cliente '+str(n),'55119999'+str(n))).lastrowid
   c.execute('INSERT INTO identities VALUES("telegram",?,?)',('conn:'+str(id)+':'+str(100+n),cid))
   c.execute('INSERT INTO marketing_consents VALUES(?,"telegram","opted_in","Autorização expressa em chat",?)',(cid,time.time()))
  campaign=c.execute('INSERT INTO marketing_campaigns(title,channel,audience,content,created,updated) VALUES("Oferta","telegram","all","Novidades Shelby",?,?)',(time.time(),time.time())).lastrowid
 return id,campaign

def policy(id,**kw):
 if kw.get('target','people')!='groups' and 'contacts' not in kw:
  with db() as c:kw['contacts']=[r[0] for r in c.execute('SELECT customer_id FROM marketing_consents WHERE status="opted_in" ORDER BY customer_id')]
 return {'account_id':id,'interval':60,'daily_limit':100,'hour_start':0,'hour_end':24,'weekdays':list(range(7)),'confirmed':True,**kw}

def test_interval_consent_ack_and_pause():
 id,cid=seed()
 with client() as x:
  assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',json=policy(id)).json()['recipients']==3
  now=time.time()
  with db() as c:
   c.execute('BEGIN IMMEDIATE');first=claim(c,id,now);assert first and first['peer']=='100'
   assert claim(c,id,now+5) is None
  assert x.post(f'/internal/accounts/{id}/marketing/{first["id"]}/ack',headers=AUTH,json={'success':True}).status_code==200
  with db() as c:
   customer=c.execute('SELECT customer_id FROM identities WHERE peer=?',('conn:'+str(id)+':101',)).fetchone()[0]
   c.execute('BEGIN IMMEDIATE')
   c.execute('UPDATE marketing_consents SET status="opted_out" WHERE customer_id=?',(customer,))
   assert claim(c,id,now+61) is None  # 1 min é rápido demais: piso humano de 3 min
   c.execute('UPDATE service_accounts SET updated=?',(now+400,))
   second=claim(c,id,now+400);assert second['peer']=='102'
  assert x.post(f'/internal/accounts/{id}/marketing/{second["id"]}/ack',headers=AUTH,json={'success':False,'error':'Permissão de envio negada'}).status_code==200
  d=x.get(f'/api/ui/marketing/campaigns/{cid}/report').json();assert d['run']['status']=='paused' and d['counts']=={'failed':1,'sent':1,'skipped':1}
  with db() as c:assert claim(c,id,now+500) is None

def test_daily_limit_window_scheduling_and_no_retries():
 id,cid=seed()
 with client() as x:
  tomorrow=time.time()+86400
  assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',json=policy(id,start_at=tomorrow,daily_limit=1)).status_code==200
  with db() as c:
   c.execute('BEGIN IMMEDIATE');assert claim(c,id) is None
   c.execute('UPDATE campaign_runs SET start_at=0')
   now=time.time();job=claim(c,id,now);assert job
   assert claim(c,id,now+61) is None
   c.execute('UPDATE service_accounts SET updated=?',(now+130,))
   assert claim(c,id,now+130) is None
   assert c.execute('SELECT status FROM marketing_deliveries WHERE id=?',(job['id'],)).fetchone()[0]=='uncertain'
   assert c.execute('SELECT status FROM campaign_runs').fetchone()[0]=='paused'
  assert x.post(f'/api/ui/marketing/campaigns/{cid}/run',json={'action':'resume'}).status_code==200
  with db() as c:
   c.execute('BEGIN IMMEDIATE');c.execute('UPDATE campaign_runs SET hour_start=23,hour_end=24')
   daytime=datetime.now(TZ).replace(hour=12).timestamp();c.execute('UPDATE service_accounts SET updated=?',(daytime,));assert claim(c,id,daytime) is None

def test_selected_groups_only_and_authorization_rechecked():
 id,cid=seed()
 with db() as c:
  g1=c.execute('INSERT INTO marketing_groups(account_id,peer,name,available,authorized,source,updated) VALUES(?,"-100100100","Grupo 1",1,1,"Administrador autorizou",?)',(id,time.time())).lastrowid
  g2=c.execute('INSERT INTO marketing_groups(account_id,peer,name,available,authorized,source,updated) VALUES(?,"-100200200","Grupo 2",1,1,"Administrador autorizou",?)',(id,time.time())).lastrowid
 with client() as x:
  assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',json=policy(id,target='groups',groups=[g2])).json()['recipients']==1
  with db() as c:
   assert c.execute('SELECT peer FROM marketing_deliveries').fetchone()[0]=='-100200200'
   c.execute('BEGIN IMMEDIATE');c.execute('UPDATE marketing_groups SET authorized=0 WHERE id=?',(g2,));assert claim(c,id) is None
   assert c.execute('SELECT status FROM marketing_deliveries').fetchone()[0]=='skipped'

def test_accounts_routing_and_default_queue_isolation():
 with client() as x:
  id=x.post('/api/accounts',json={'name':'WhatsApp atendimento','channel':'whatsapp','purpose':'attendance'}).json()['id']
  r=x.post(f'/internal/accounts/{id}/events',headers=AUTH,json={'channel':'whatsapp','peer':'5511999999999@c.us','event_id':'one','verified_phone':'5511999999999','name':'Teste','action':'home'});assert r.status_code==200,r.text
  with db() as c:
   row=c.execute('SELECT connection_id,peer FROM outbox').fetchone();assert row['connection_id']==id and row['peer']=='5511999999999@c.us'
  assert x.get('/internal/outbox/whatsapp',headers=AUTH).json()==[]
  pending=x.get(f'/internal/accounts/{id}/outbox',headers=AUTH).json();assert len(pending)==1 and 'media' not in pending[0]['payload'] and pending[0]['payload']['options']
  assert x.post(f'/internal/accounts/{id}/heartbeat',headers=AUTH,json={'status':'connected','identity':'5511777777777'}).status_code==200
  other=x.post('/api/accounts',json={'name':'Outra conta','channel':'whatsapp','purpose':'marketing'}).json()['id']
  x.post(f'/internal/accounts/{other}/heartbeat',headers=AUTH,json={'status':'connected','identity':'5511777777777'})
  assert x.get(f'/api/accounts/{other}').json()['enabled']==0
  init_db();assert len(x.get('/api/accounts').json())==2

def test_telegram_duplicate_tokens_and_invalid_schedule():
 id,cid=seed()
 with client() as x:
  assert x.post('/api/accounts',json={'name':'Duplicado','channel':'telegram','token':'123456:abcdefghijklmnopqrstuvwx'}).status_code==409
  assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',json=policy(id,confirmed=False)).status_code==422
  assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',json=policy(id,hour_start=22,hour_end=10)).status_code==422
  assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',json=policy(id,weekdays=[8])).status_code==422

def test_telegram_worker_sends_and_confirms_with_fake_platform(monkeypatch):
 import importlib.util,httpx,pytest
 from pathlib import Path
 id,cid=seed()
 sent=[];trace=[]
 with client() as x:
  x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',json=policy(id))
  calls=0
  def transport(request):
   nonlocal calls
   trace.append(request.url.path.split('/')[-1])
   if request.url.host=='api.telegram.org':
    method=request.url.path.split('/')[-1];body=json.loads(request.content or b'{}')
    results={'getMe':{'id':123456,'username':'test_marketing'},'getWebhookInfo':{'url':''},'getUpdates':[],'setMyCommands':True,'sendMessage':{'message_id':1}}
    if method=='sendMessage':sent.append(body)
    return httpx.Response(200,json={'ok':True,'result':results[method]})
   if request.url.path.endswith('/config'):
    calls+=1
    if calls>1:raise KeyboardInterrupt
   result=x.request(request.method,str(request.url).replace('http://testserver',''),content=request.content,headers={'Authorization':'Bearer '+WORKER_TOKEN,'Content-Type':'application/json'})
   trace.append(result.status_code)
   return httpx.Response(result.status_code,content=result.content,headers={'content-type':'application/json'})
  original=httpx.Client
  spec=importlib.util.spec_from_file_location('tgworker',Path('workers/telegram/bot.py'));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  monkeypatch.setattr(module,'CONNECTION_ID',id);monkeypatch.setattr(module,'BASE','http://testserver');monkeypatch.setenv('WORKER_DATA',__import__('tempfile').mkdtemp(prefix='tgworker-test-'))
  monkeypatch.setattr(module.httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(transport),**kw))
  with pytest.raises(KeyboardInterrupt):module.main()
  assert len(sent)==1 and sent[0]['chat_id']=='100' and 'envie SAIR' in sent[0]['text'],json.dumps(trace)
  with db() as c:assert c.execute("SELECT count(*) FROM marketing_deliveries WHERE status='sent'").fetchone()[0]==1,json.dumps(trace)

def test_daily_limit_counts_confirmed_sends_and_other_campaigns():
 id,cid=seed()
 with client() as x:
  x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',json=policy(id,daily_limit=1))
  with db() as c:c.execute('BEGIN IMMEDIATE');now=time.time();job=claim(c,id,now)
  x.post(f'/internal/accounts/{id}/marketing/{job["id"]}/ack',headers=AUTH,json={'success':True})
  with db() as c:
   c.execute('BEGIN IMMEDIATE');c.execute('UPDATE service_accounts SET updated=?',(now+61,));assert claim(c,id,now+61) is None

def test_explicit_optin_and_optout_on_marketing_account_without_attendance():
 with client() as x:
  id=x.post('/api/accounts',json={'name':'Marketing WA','channel':'whatsapp','purpose':'marketing'}).json()['id']
  body={'channel':'whatsapp','peer':'5511999999999@c.us','event_id':'start','verified_phone':'5511999999999','name':'Teste','text':'Olá'}
  assert x.post(f'/internal/accounts/{id}/events',headers=AUTH,json=body).status_code==200
  with db() as c:assert c.execute('SELECT count(*) FROM marketing_consents').fetchone()[0]==0
  body.update(event_id='optin',text='QUERO RECEBER');x.post(f'/internal/accounts/{id}/events',headers=AUTH,json=body)
  with db() as c:assert c.execute('SELECT status FROM marketing_consents').fetchone()[0]=='opted_in'
  body.update(event_id='optout',text='SAIR');x.post(f'/internal/accounts/{id}/events',headers=AUTH,json=body)
  with db() as c:assert c.execute('SELECT status FROM marketing_consents').fetchone()[0]=='opted_out'
  assert len(x.get(f'/internal/accounts/{id}/outbox',headers=AUTH).json())==3

def test_client_exclusion_keeps_trial_block_and_restore_does_not_optin():
 with client() as x:
  with db() as c:
   customer=c.execute('INSERT INTO customers(name,phone) VALUES("Cliente","5511999999999")').lastrowid
   c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,"family","review",?)',(customer,time.time()))
   tid=c.execute('SELECT id FROM trials').fetchone()[0]
  assert x.post(f'/api/ui/customer/{customer}/archive',json={'archived':True}).status_code==200
  assert x.get('/api/ui/list/customers').json()['total']==0
  assert x.get('/api/ui/list/customers?segment=contacts&status=archived').json()['total']==1
  assert x.get(f'/api/ui/trial/{tid}').json()['status']=='review'
  assert x.post(f'/api/ui/trial/{tid}/manage',json={'action':'record','access':'Usuário real / senha real','expires':'2099-01-01T00:00:00-03:00'}).status_code==200
  assert x.get(f'/api/ui/trial/{tid}').json()['response']=='Usuário real / senha real'
  assert x.post(f'/api/ui/trial/{tid}/manage',json={'action':'close'}).status_code==200
  assert x.get(f'/api/ui/trial/{tid}').json()['status']=='expired'
  x.post(f'/api/ui/customer/{customer}/archive',json={'archived':False})
  with db() as c:assert c.execute('SELECT count(*) FROM trials WHERE customer_id=?',(customer,)).fetchone()[0]==1


@__import__('pytest').mark.parametrize('animation_fails',[False,True])
def test_telegram_animated_welcome_keeps_menu_on_success_or_failure(monkeypatch,animation_fails):
 import importlib.util,httpx,pytest,tempfile
 from pathlib import Path
 from app.db import queue
 with client() as x:
  id=x.post('/api/accounts',json={'name':'Telegram atendimento','channel':'telegram','purpose':'attendance','token':'123456:abcdefghijklmnopqrstuvwx'}).json()['id']
  with db() as c:
   queue(c,'telegram','conn:'+str(id)+':100','',media='welcome')
   queue(c,'telegram','conn:'+str(id)+':100','Olá!',[['home','↩️ Menu principal']])
  calls=0;animation=[];messages=[]
  def transport(request):
   nonlocal calls
   if request.url.host=='api.telegram.org':
    method=request.url.path.split('/')[-1]
    if method=='sendAnimation':
     animation.append(request.content)
     assert b'video/mp4' in request.content and b'ftyp' in request.content
     return httpx.Response(400 if animation_fails else 200,json={'ok':not animation_fails,'result':{'message_id':1}})
    body=json.loads(request.content or b'{}')
    if method=='sendMessage':messages.append(body)
    results={'getMe':{'id':123456,'username':'test_support'},'getWebhookInfo':{'url':''},'getUpdates':[],'setMyCommands':True,'sendMessage':{'message_id':2}}
    return httpx.Response(200,json={'ok':True,'result':results[method]})
   if request.url.path.endswith('/config'):
    calls+=1
    if calls>1:raise KeyboardInterrupt
   r=x.request(request.method,str(request.url).replace('http://testserver',''),content=request.content,headers={'Authorization':'Bearer '+WORKER_TOKEN,'Content-Type':'application/json'})
   return httpx.Response(r.status_code,content=r.content,headers={'content-type':'application/json'})
  original=httpx.Client
  spec=importlib.util.spec_from_file_location('tg_welcome',Path('workers/telegram/bot.py'));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  monkeypatch.setattr(module,'CONNECTION_ID',id);monkeypatch.setattr(module,'BASE','http://testserver');monkeypatch.setenv('WORKER_DATA',tempfile.mkdtemp(prefix='tg-welcome-'))
  monkeypatch.setattr(module.httpx,'Client',lambda **kw:original(transport=httpx.MockTransport(transport),**kw))
  with pytest.raises(KeyboardInterrupt):module.main()
  assert len(animation)==1 and len(messages)==1 and messages[0]['reply_markup']['inline_keyboard'][0][0]['text']=='↩️ Menu principal'
  with db() as c:
   assert c.execute("SELECT count(*) FROM outbox WHERE status='sent'").fetchone()[0]==(1 if animation_fails else 2)
   assert c.execute("SELECT count(*) FROM outbox WHERE status='skipped'").fetchone()[0]==int(animation_fails)

def test_premium_render_pacing_warmup_and_score():
 from app.campaign_delivery import render,pace,warmup_limit
 from app.marketing import delivery_score
 out=render('{Oi|Olá} {primeiro_nome}, novidades!','Maria Souza')
 assert out in ('Oi Maria, novidades!','Olá Maria, novidades!')
 assert render('Oi {nome}','')=='Oi cliente'
 for _ in range(50):assert 180<=pace(180,True)<=324  # variação +0% a +80%, nunca encurta
 assert pace(60,False)==60
 now=time.time();assert warmup_limit({'marketing_since':now},now)==20 and warmup_limit({'marketing_since':now-2*86400},now)==50
 assert delivery_score('{Oi|Olá} {primeiro_nome}, chegou a nova grade do Shelby Systems. Quer conhecer?')['score']>=85
 assert delivery_score('GRÁTIS!!! CLIQUE AQUI bit.ly/x http://a http://b')['score']<50

def test_premium_schedule_flags_and_personalized_claim():
 id,cid=seed()
 with db() as c:c.execute('UPDATE marketing_campaigns SET content="{Oi|Olá} {primeiro_nome}" WHERE id=?',(cid,))
 with client() as x:
  assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',json=policy(id,humanize=True,warmup=True,optout_guard=True)).status_code==200
  with db() as c:
   run=c.execute('SELECT humanize,warmup,optout_guard FROM campaign_runs').fetchone();assert tuple(run)==(1,1,1)
   c.execute('BEGIN IMMEDIATE');job=claim(c,id,time.time());assert job['payload']['text'].split('\n')[0] in ('Oi Cliente','Olá Cliente')
  h=x.get('/api/ui/marketing/health').json();assert h['accounts'][0]['sent_today']==1
  assert x.post('/api/ui/marketing/score',json={'content':'Oi'}).json()['score']<100
