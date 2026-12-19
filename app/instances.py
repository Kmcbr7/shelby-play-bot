"""Contas adicionais com workers, sessões e filas independentes."""
import json,re,time
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from .db import db,audit
from .security import encrypt,decrypt
SCHEMA='''
CREATE TABLE IF NOT EXISTS service_accounts(id INTEGER PRIMARY KEY,name TEXT,channel TEXT,purpose TEXT,enabled INTEGER DEFAULT 1,attendance INTEGER DEFAULT 0,marketing INTEGER DEFAULT 0,token TEXT DEFAULT '',status TEXT DEFAULT 'starting',qr TEXT DEFAULT '',qr_created REAL DEFAULT 0,identity TEXT DEFAULT '',detail TEXT DEFAULT '',updated REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS account_commands(id INTEGER PRIMARY KEY,account_id INTEGER REFERENCES service_accounts(id),action TEXT,status TEXT DEFAULT 'pending',created REAL,message TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS marketing_groups(id INTEGER PRIMARY KEY,account_id INTEGER REFERENCES service_accounts(id),peer TEXT,name TEXT,available INTEGER DEFAULT 0,authorized INTEGER DEFAULT 0,source TEXT DEFAULT '',updated REAL,kind TEXT DEFAULT 'group',UNIQUE(account_id,peer));
'''
def account(c,id):
 r=c.execute('SELECT * FROM service_accounts WHERE id=?',(id,)).fetchone()
 if not r:raise HTTPException(404,'Conta não encontrada')
 return dict(r)
def public(r):
 r=dict(r);r['configured']=bool(r.pop('token','')) if r['channel']=='telegram' else True
 online=time.time()-r['updated']<90;r['worker_online']=online
 if not online:r['status']='offline';r['qr']=''
 if time.time()-r['qr_created']>45 or r['status']!='qr_required':r['qr']=''
 r['qr_expires']=r['qr_created']+45 if r['qr'] else 0
 return r
class NewAccount(BaseModel):
 name:str=Field(min_length=3,max_length=80)
 channel:Literal['whatsapp','telegram']
 purpose:Literal['attendance','marketing','both']='marketing'
 token:str=Field(default='',max_length=200)
class Change(BaseModel):
 action:Literal['connect','refresh','disconnect','reset','groups','pause','resume','marketing_on','marketing_off','restart']
class GroupPermission(BaseModel):
 authorized:bool
 source:str=Field(min_length=10,max_length=500)
class GroupLookup(BaseModel):
 peer:str=Field(pattern=r'^-\d{5,20}$')

def marketing_incoming(c,acc,event,peer):
 from .marketing import handle_optout,clear_suppression
 import unicodedata
 text=unicodedata.normalize('NFKD',event.text).encode('ascii','ignore').decode().strip().lower()
 def reply(message,contact=False):
  c.execute('INSERT INTO outbox(channel,peer,payload,created,connection_id,kind) VALUES(?,?,?,?,?,"marketing_service")',(acc['channel'],event.peer,json.dumps({'text':message,'options':[],'request_contact':contact}),time.time(),acc['id']))
 data={**event.model_dump(),'peer':peer,'event_id':str(acc['id'])+':'+event.event_id}
 if handle_optout(c,data):
  if not c.execute('SELECT 1 FROM settings WHERE key=?',('optout_reply:'+data['event_id'],)).fetchone():
   reply('Descadastro registrado. Você não receberá novas promoções neste canal. Seu acesso contratado permanece ativo.')
   c.execute('INSERT OR IGNORE INTO settings VALUES(?,"sent")',('optout_reply:'+data['event_id'],))
  return True
 if text=='quero receber':
  if not c.execute('INSERT OR IGNORE INTO events VALUES(?,?)',(acc['channel'],data['event_id'])).rowcount:return True
  who=c.execute('SELECT customer_id FROM identities WHERE channel=? AND peer=?',(acc['channel'],peer)).fetchone()
  if not who and acc['channel']=='telegram':
   raw=peer.split(':',2)[2] if peer.startswith('conn:') else peer
   cid=c.execute('INSERT INTO customers(phone,name) VALUES(?,?)',('tg:'+str(acc['id'])+':'+raw,(event.name or 'Cliente Telegram')[:100])).lastrowid
   c.execute('INSERT OR IGNORE INTO identities VALUES(?,?,?)',(acc['channel'],peer,cid))
   who={'customer_id':cid}
  if not who:
   reply('Para registrar sua autorização, compartilhe seu próprio contato pelo botão. Depois envie QUERO RECEBER para confirmar.',True)
  else:
   source='Autorização expressa QUERO RECEBER · '+datetime_now()+' · evento '+data['event_id']
   c.execute('INSERT INTO marketing_consents VALUES(?,?,"opted_in",?,?) ON CONFLICT(customer_id,channel) DO UPDATE SET status="opted_in",source=excluded.source,updated=excluded.updated',(who['customer_id'],acc['channel'],source,time.time()))
   clear_suppression(c,who['customer_id'],acc['channel'])
   audit(c,'cliente','marketing_optin',str(who['customer_id'])+':'+acc['channel'])
   reply('Autorização registrada para receber promoções da Shelby Systems neste canal. Para cancelar, envie SAIR.')
  return True
 if acc['purpose']=='marketing':
  if not c.execute('INSERT OR IGNORE INTO events VALUES(?,?)',(acc['channel'],data['event_id'])).rowcount:return True
  who=c.execute('SELECT 1 FROM identities WHERE channel=? AND peer=?',(acc['channel'],peer)).fetchone()
  reply('Olá! Este é o canal de novidades da Shelby Systems. Para autorizar promoções, envie QUERO RECEBER. Para cancelar, envie SAIR.'+(' Compartilhe seu próprio contato para se identificar.' if not who else ''),not bool(who))
  return True
 return False

def datetime_now():
 from datetime import datetime
 from zoneinfo import ZoneInfo
 return datetime.now(ZoneInfo('America/Sao_Paulo')).isoformat()

def register(app,admin,worker):
 ui=APIRouter(prefix='/api/accounts',dependencies=[Depends(admin)])
 internal=APIRouter(prefix='/internal/accounts',dependencies=[Depends(worker)])
 @ui.get('')
 def listing():
  with db() as c:return [public(r) for r in c.execute("SELECT * FROM service_accounts WHERE purpose!='robots' ORDER BY id")]
 @ui.post('')
 def create(b:NewAccount,s=Depends(admin)):
  if not b.name.strip():raise HTTPException(422,'Informe o nome')
  if b.channel=='telegram' and not re.fullmatch(r'\d{5,20}:[A-Za-z0-9_-]{20,150}',b.token):raise HTTPException(422,'Token Telegram inválido')
  with db() as c:
   if c.execute('SELECT count(*) FROM service_accounts').fetchone()[0]>=20:raise HTTPException(409,'Limite de 20 contas adicionais neste servidor')
   if b.channel=='telegram':
    tokens=[r[0] for r in c.execute('SELECT token FROM service_accounts WHERE channel="telegram" AND token!=""')]
    primary=c.execute('SELECT value FROM settings WHERE key="telegram_token"').fetchone()
    if primary and primary[0]:tokens.append(primary[0])
    import os
    if b.token==os.getenv('TELEGRAM_BOT_TOKEN','') or any(decrypt(t)==b.token for t in tokens):raise HTTPException(409,'Este bot já está cadastrado. Use uma conta exclusiva.')
   id=c.execute('INSERT INTO service_accounts(name,channel,purpose,attendance,token) VALUES(?,?,?,?,?)',(b.name.strip(),b.channel,b.purpose,int(b.purpose!='marketing'),encrypt(b.token) if b.token else '')).lastrowid
   audit(c,str(s['admin_id']),'account_created',id)
   return {'id':id}
 @ui.get('/{id}')
 def detail(id:int):
  with db() as c:return public(account(c,id))
 @ui.post('/{id}/action')
 def action(id:int,b:Change,s=Depends(admin)):
  with db() as c:
   r=account(c,id)
   if b.action=='restart':c.execute('UPDATE service_accounts SET worker_epoch=worker_epoch+1 WHERE id=?',(id,))
   elif b.action in ['marketing_on','marketing_off']:
    if r['purpose']=='attendance':raise HTTPException(409,'Conta exclusiva de atendimento. Crie uma conta de Marketing ou Ambos.')
    c.execute('UPDATE service_accounts SET marketing=? WHERE id=?',(int(b.action=='marketing_on'),id))
   elif b.action in ['pause','resume']:
    if r['purpose']=='marketing':raise HTTPException(409,'Conta exclusiva de Marketing')
    c.execute('UPDATE service_accounts SET attendance=? WHERE id=?',(int(b.action=='resume'),id))
   else:
    if b.action!='groups':c.execute('UPDATE service_accounts SET enabled=? WHERE id=?',(int(b.action not in ['disconnect','reset']),id))
    if b.action in ['disconnect','reset']:c.execute('UPDATE service_accounts SET marketing=0,qr="" WHERE id=?',(id,))
    if not c.execute('SELECT 1 FROM account_commands WHERE account_id=? AND action=? AND status IN ("pending","processing") AND created>?',(id,b.action,time.time()-120)).fetchone():
     c.execute('INSERT INTO account_commands(account_id,action,created) VALUES(?,?,?)',(id,b.action,time.time()))
   audit(c,str(s['admin_id']),'account_'+b.action,id)
   return {'ok':True}
 @ui.get('/{id}/activity')
 def activity(id:int):
  with db() as c:
   account(c,id)
   return {'counts':{r['status']:r['n'] for r in c.execute('SELECT status,count(*) AS n FROM outbox WHERE connection_id=? GROUP BY status',(id,))},'items':[dict(r) for r in c.execute('SELECT id,peer,status,attempts,created FROM outbox WHERE connection_id=? ORDER BY id DESC LIMIT 50',(id,))],'commands':[dict(r) for r in c.execute('SELECT action,status,message,created FROM account_commands WHERE account_id=? ORDER BY id DESC LIMIT 20',(id,))],'campaigns':{r['status']:r['n'] for r in c.execute('SELECT status,count(*) AS n FROM marketing_deliveries WHERE account_id=? GROUP BY status',(id,))}}

 @ui.get('/{id}/groups')
 def groups(id:int):
  with db() as c:account(c,id);return [dict(r) for r in c.execute('SELECT * FROM marketing_groups WHERE account_id=? ORDER BY name',(id,))]
 @ui.post('/{id}/groups/lookup')
 def lookup(id:int,b:GroupLookup,s=Depends(admin)):
  with db() as c:
   r=account(c,id)
   if r['channel']!='telegram':raise HTTPException(409,'Use Sincronizar grupos para WhatsApp')
   c.execute('INSERT INTO account_commands(account_id,action,created) VALUES(?,?,?)',(id,'group:'+b.peer,time.time()))
   audit(c,str(s['admin_id']),'group_lookup',id)
  return {'ok':True}
 @ui.put('/{id}/groups/{gid}')
 def permission(id:int,gid:int,b:GroupPermission,s=Depends(admin)):
  if len(b.source.strip())<10:raise HTTPException(422,'Informe a origem da permissão do administrador')
  with db() as c:
   if not c.execute('SELECT 1 FROM marketing_groups WHERE id=? AND account_id=?',(gid,id)).fetchone():raise HTTPException(404)
   c.execute('UPDATE marketing_groups SET authorized=?,source=? WHERE id=?',(int(b.authorized),b.source.strip(),gid))
   audit(c,str(s['admin_id']),'group_permission',str(gid)+' | '+b.source.strip())
  return {'ok':True}
 @internal.get('')
 def worker_accounts():
  with db() as c:return [dict(r) for r in c.execute('SELECT id,channel,worker_epoch FROM service_accounts')]
 @internal.get('/{id}/config')
 def config(id:int):
  with db() as c:
   r=account(c,id);data={'enabled':bool(r['enabled']),'attendance':bool(r['attendance']),'marketing':bool(r['marketing']),'purpose':r['purpose'],'token':decrypt(r['token']) if r['token'] else ''}
   if r['purpose']=='robots':
    from .robots import worker_robot
    data['robot']=worker_robot(c,id)
   return data
 @internal.post('/{id}/heartbeat')
 def heartbeat(id:int,b:dict):
  with db() as c:
   r=account(c,id);identity=str(b.get('identity',''))[:100]
   duplicate=identity and b.get('status')=='connected' and (c.execute('SELECT 1 FROM service_accounts WHERE channel=? AND identity=? AND id!=? AND enabled=1 AND status="connected"',(r['channel'],identity,id)).fetchone() or c.execute('SELECT 1 FROM connections WHERE channel=? AND identity=? AND status="connected"',(r['channel'],identity)).fetchone())
   if duplicate:
    c.execute('UPDATE service_accounts SET enabled=0,marketing=0,attendance=0,status="error",detail="Conta já conectada em outro serviço. Use uma conta exclusiva.",updated=? WHERE id=?',(time.time(),id))
    if r['purpose']=='robots':
     from .robots import log_robot
     log_robot(c,id,'Número duplicado em outro serviço: robô desativado. Use um número exclusivo.','error')
    return {'ok':False}
   qr=str(b.get('qr',''))
   if qr and (len(qr)>400000 or not re.fullmatch(r'data:image/png;base64,[A-Za-z0-9+/=]+',qr)):raise HTTPException(422)
   pair=str(b.get('pair_code',''))
   if pair and not re.fullmatch(r'[A-Z0-9]{4}-[A-Z0-9]{4}',pair):pair=''
   new_status=str(b.get('status','error'))[:30];new_detail=str(b.get('detail',''))[:500]
   c.execute('UPDATE service_accounts SET status=?,qr=?,qr_created=?,identity=?,detail=?,updated=?,pair_code=?,pair_created=? WHERE id=?',(new_status,qr,float(b.get('qr_created',0)),identity,new_detail,time.time(),pair,float(b.get('pair_created',0) or 0),id))
   if r['purpose']=='robots' and (r['status']!=new_status or (r['detail'] or '')!=new_detail):
    from .robots import log_robot
    level='ok' if new_status=='connected' else 'error' if new_status in ('error','offline') else 'warn' if new_status in ('qr_required','code_required','qr_expired','code_expired','unpaired') else 'info'
    log_robot(c,id,(new_detail or ('Status do robô: '+new_status)),level)
   return {'ok':True}
 @internal.get('/{id}/known-groups')
 def known_groups(id:int):
  with db() as c:account(c,id);return [dict(r) for r in c.execute('SELECT peer FROM marketing_groups WHERE account_id=?',(id,))]
 @internal.get('/{id}/commands')
 def commands(id:int):
  with db() as c:
   account(c,id);c.execute('BEGIN IMMEDIATE')
   c.execute('UPDATE account_commands SET status="failed",message="Ação expirou" WHERE account_id=? AND status="processing" AND created<?',(id,time.time()-120))
   r=c.execute('SELECT id,action,phone FROM account_commands WHERE account_id=? AND status="pending" ORDER BY id LIMIT 1',(id,)).fetchone()
   if not r:return []
   c.execute('UPDATE account_commands SET status="processing" WHERE id=?',(r['id'],));return [dict(r)]
 @internal.post('/{id}/commands/{cid}/ack')
 def ack(id:int,cid:int,b:dict):
  with db() as c:c.execute('UPDATE account_commands SET status=?,message=? WHERE id=? AND account_id=?',('done' if b.get('success') else 'failed',str(b.get('message',''))[:300],cid,id))
  return {'ok':True}
 @internal.post('/{id}/groups')
 def sync(id:int,b:dict):
  with db() as c:
   r=account(c,id);full=bool(b.get('full'));items=b.get('items',[])
   if not isinstance(items,list) or len(items)>2000:raise HTTPException(422)
   if full:c.execute('UPDATE marketing_groups SET available=0 WHERE account_id=?',(id,))
   for item in items:
    peer=str(item.get('peer',''));valid=re.fullmatch(r'\d{5,30}(?:-\d+)?@g\.us',peer) if r['channel']=='whatsapp' else re.fullmatch(r'-\d{5,20}',peer)
    if not valid:continue
    kind=item.get('kind') if item.get('kind') in ('group','channel') else 'group'
    c.execute('INSERT INTO marketing_groups(account_id,peer,name,available,updated,kind) VALUES(?,?,?,?,?,?) ON CONFLICT(account_id,peer) DO UPDATE SET name=excluded.name,available=excluded.available,updated=excluded.updated,kind=excluded.kind',(id,peer,str(item.get('name',peer))[:150],int(bool(item.get('available'))),time.time(),kind))
  return {'ok':True}
 @internal.get('/{id}/outbox')
 def outbox(id:int):
  with db() as c:
   c.execute('BEGIN IMMEDIATE');r=account(c,id)
   if not r['enabled']:return []
   rows=c.execute('SELECT * FROM outbox WHERE connection_id=? AND (?=1 OR kind IN ("marketing_service","zapgram")) AND status IN ("pending","leased") AND available<=? ORDER BY id LIMIT 10',(id,int(r['attendance']),time.time())).fetchall()
   for row in rows:c.execute('UPDATE outbox SET status="leased",available=? WHERE id=?',(time.time()+60,row['id']))
   return [{'id':x['id'],'peer':x['peer'],'payload':json.loads(x['payload'])} for x in rows]
 @internal.post('/{id}/events')
 def event(id:int,b:dict):
  from .main import BotEvent,bot_event
  from fastapi import BackgroundTasks
  with db() as c:
   r=account(c,id)
   if r['purpose']=='robots':return {'ok':True,'ignored':True}
   raw=BotEvent.model_validate({**b,'channel':r['channel']})
   from .textsafe import ignored_peer
   if ignored_peer(raw.peer):return {'ok':True,'ignored':True}
   peer='conn:'+str(id)+':'+raw.peer
   # Uma identidade de Telegram só é vinculada se já reconhecida ou contato verificado.
   customer=c.execute('SELECT customer_id FROM identities WHERE channel=? AND peer=?',(r['channel'],raw.peer)).fetchone()
   if raw.verified_phone:
    c.execute('INSERT OR IGNORE INTO customers(phone,name) VALUES(?,?)',(raw.verified_phone,raw.name))
    customer=c.execute('SELECT id AS customer_id FROM customers WHERE phone=?',(raw.verified_phone,)).fetchone()
   if customer:c.execute('INSERT OR IGNORE INTO identities VALUES(?,?,?)',(r['channel'],peer,customer['customer_id']))
   if marketing_incoming(c,r,raw,peer):return {'ok':True,'marketing_received':True}
  tasks=BackgroundTasks()
  # FastAPI precisa executar geração e suporte após a resposta, tal como no canal principal.
  from fastapi.responses import JSONResponse
  result=bot_event(BotEvent.model_validate({**raw.model_dump(),'peer':peer,'event_id':str(id)+':'+raw.event_id,'connection_id':id}),tasks)
  return JSONResponse(result,background=tasks)
 app.include_router(ui);app.include_router(internal)
