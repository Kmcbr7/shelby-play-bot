"""Fila de campanhas com consentimento revalidado e limites por conexão."""
import json,time,random,re
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from .db import db,audit
from .instances import account
from .panel_api import customer_status
from .segmentation import parse_filters,matches
from .master import master_customer_ids
TZ=ZoneInfo('America/Sao_Paulo')
SCHEMA='''
CREATE TABLE IF NOT EXISTS campaign_runs(campaign_id INTEGER PRIMARY KEY REFERENCES marketing_campaigns(id),account_id INTEGER REFERENCES service_accounts(id),start_at REAL,interval INTEGER,daily_limit INTEGER,hour_start INTEGER,hour_end INTEGER,weekdays TEXT,target TEXT,status TEXT,next_at REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS marketing_deliveries(id INTEGER PRIMARY KEY,campaign_id INTEGER REFERENCES marketing_campaigns(id),account_id INTEGER REFERENCES service_accounts(id),peer TEXT,customer_id INTEGER,group_id INTEGER,status TEXT DEFAULT 'pending',started REAL DEFAULT 0,sent REAL DEFAULT 0,error TEXT DEFAULT '',UNIQUE(campaign_id,peer));
CREATE TABLE IF NOT EXISTS marketing_account_clock(account_id INTEGER PRIMARY KEY REFERENCES service_accounts(id),next_at REAL DEFAULT 0);
'''
class Schedule(BaseModel):
 account_id:int=Field(gt=0)
 start_at:float=Field(default=0,ge=0)
 interval:int=Field(default=60,ge=30,le=86400)
 daily_limit:int=Field(default=100,ge=1,le=1000)
 hour_start:int=Field(default=8,ge=0,le=23)
 hour_end:int=Field(default=20,ge=1,le=24)
 weekdays:list[int]=Field(default=[0,1,2,3,4,5],min_length=1,max_length=7)
 target:Literal['people','groups']='people'
 groups:list[int]=Field(default=[],max_length=2000)
 humanize:bool=False
 warmup:bool=False
 optout_guard:bool=False
 confirmed:bool=False
class RunAction(BaseModel):
 action:Literal['pause','resume','cancel']
class Ack(BaseModel):
 success:bool
 error:str=Field(default='',max_length=300)


SPIN=re.compile(r'\{([^{}]*\|[^{}]*)\}')
def render(text,name=''):
 """Personaliza e varia o texto: {nome}, {primeiro_nome} e {Oi|Olá|E aí}."""
 first=(name or '').strip().split(' ')[0] if name else ''
 for key,value in (('{nome}',(name or '').strip() or 'cliente'),('{primeiro_nome}',first or 'cliente')):text=text.replace(key,value)
 for _ in range(20):
  new=SPIN.sub(lambda m:random.choice(m.group(1).split('|')),text)
  if new==text:break
  text=new
 return text
def pace(interval,humanize):
 return int(interval*random.uniform(1.0,1.6)) if humanize else interval
def warmup_limit(acc,now):
 since=acc.get('marketing_since') or now
 days=max(0,int((now-since)//86400))
 return 20+15*days
def optout_tripped(c,run):
 if not run['optout_guard']:return False
 sent=c.execute('SELECT peer FROM marketing_deliveries WHERE campaign_id=? AND status="sent" AND customer_id IS NOT NULL',(run['campaign_id'],)).fetchall()
 if len(sent)<10:return False
 peers=[r['peer'] for r in sent];channel=run['channel'];acc=run['account_id']
 marks=','.join('?' for _ in peers)
 outs=c.execute(f'SELECT count(DISTINCT peer) FROM marketing_suppressions WHERE channel=? AND created>=? AND (peer IN ({marks}) OR peer IN ({marks}))',(channel,run['start_at'],*peers,*['conn:'+str(acc)+':'+p for p in peers])).fetchone()[0]
 return outs>=max(3,len(peers)*0.05)

def recipients(c,campaign,acc,target,groups):
 if target=='groups':
  if not groups:raise HTTPException(422,'Escolha ao menos um grupo autorizado')
  rows=c.execute('SELECT * FROM marketing_groups WHERE account_id=? AND id IN ('+','.join('?' for _ in groups)+')',(acc['id'],*groups)).fetchall()
  if len(rows)!=len(set(groups)) or any(not r['available'] or not r['authorized'] for r in rows):raise HTTPException(409,'Um grupo não está disponível ou não tem autorização')
  return [{'peer':r['peer'],'customer_id':None,'group_id':r['id']} for r in rows]
 masters=master_customer_ids(c)
 rows=c.execute('SELECT c.*,i.peer FROM marketing_consents m JOIN customers c ON c.id=m.customer_id JOIN identities i ON i.customer_id=c.id AND i.channel=m.channel WHERE m.channel=? AND m.status="opted_in" AND i.peer LIKE ?',(acc['channel'],'conn:'+str(acc['id'])+':%')).fetchall()
 result={}
 for r in rows:
  peer=r['peer'].split(':',2)[2]
  if r['id'] in masters or r['archived'] or r['blocked']:continue
  if campaign['audience']!='all' and customer_status(r)!=campaign['audience']:continue
  if not matches(c,r,parse_filters(campaign['audience_filters'] if 'audience_filters' in campaign.keys() else None)):continue
  if c.execute('SELECT 1 FROM marketing_suppressions WHERE channel=? AND peer IN (?,?)',(acc['channel'],peer,r['peer'])).fetchone():continue
  result[r['id']]={'peer':peer,'customer_id':r['id'],'group_id':None}
 return list(result.values())

def complete(c,cid):
 pending=c.execute('SELECT count(*) FROM marketing_deliveries WHERE campaign_id=? AND status IN ("pending","sending")',(cid,)).fetchone()[0]
 if not pending:
  errors=c.execute('SELECT count(*) FROM marketing_deliveries WHERE campaign_id=? AND status IN ("failed","uncertain")',(cid,)).fetchone()[0]
  state='completed_errors' if errors else 'completed'
  c.execute('UPDATE campaign_runs SET status=? WHERE campaign_id=?',(state,cid));c.execute('UPDATE marketing_campaigns SET status=? WHERE id=?',(state,cid))

def expire_stale(c,id,now):
 # Uma operação sem ACK fica em conferência; nunca é reenviada automaticamente.
 stale=c.execute('SELECT id,campaign_id FROM marketing_deliveries WHERE account_id=? AND status="sending" AND started<?',(id,now-120)).fetchall()
 for row in stale:
  c.execute('UPDATE marketing_deliveries SET status="uncertain",error="Sem confirmação do worker. Confira o destino antes de repetir." WHERE id=?',(row['id'],))
  c.execute('UPDATE campaign_runs SET status="paused" WHERE campaign_id=?',(row['campaign_id'],));c.execute('UPDATE marketing_campaigns SET status="paused" WHERE id=?',(row['campaign_id'],))

def claim(c,id,now=None):
 now=now if now is not None else time.time();acc=account(c,id)
 if not acc['enabled'] or not acc['marketing'] or acc['status']!='connected' or now-acc['updated']>90:return None
 expire_stale(c,id,now)
 if c.execute('SELECT 1 FROM marketing_deliveries WHERE account_id=? AND status="sending"',(id,)).fetchone():return None
 if c.execute('SELECT 1 FROM outbox WHERE connection_id=? AND (?=1 OR kind="marketing_service") AND status IN ("pending","leased") LIMIT 1',(id,int(acc['attendance']))).fetchone():return None
 clock=c.execute('SELECT next_at FROM marketing_account_clock WHERE account_id=?',(id,)).fetchone()
 if clock and clock[0]>now:return None
 local=datetime.fromtimestamp(now,TZ);day_start=local.replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
 if acc['marketing'] and not acc.get('marketing_since'):
  c.execute('UPDATE service_accounts SET marketing_since=? WHERE id=?',(now,id));acc['marketing_since']=now
 runs=c.execute('SELECT r.*,m.content,m.channel,m.audience,m.audience_filters FROM campaign_runs r JOIN marketing_campaigns m ON m.id=r.campaign_id WHERE r.account_id=? AND r.status="running" AND r.start_at<=? AND r.next_at<=? ORDER BY r.next_at,r.campaign_id',(id,now,now)).fetchall()
 for run in runs:
  if local.weekday() not in json.loads(run['weekdays']) or not run['hour_start']<=local.hour<run['hour_end']:continue
  policy=c.execute('SELECT min(daily_limit),max(interval) FROM campaign_runs WHERE account_id=? AND status IN ("running","paused")',(id,)).fetchone()
  effective_limit=min(run['daily_limit'],policy[0] or run['daily_limit'])
  if run['warmup']:effective_limit=min(effective_limit,warmup_limit(acc,now))
  if optout_tripped(c,run):
   c.execute('UPDATE campaign_runs SET status="paused" WHERE campaign_id=?',(run['campaign_id'],));c.execute('UPDATE marketing_campaigns SET status="paused" WHERE id=?',(run['campaign_id'],))
   audit(c,'sistema','campaign_optout_guard',run['campaign_id']);continue
  effective_interval=max(run['interval'],policy[1] or run['interval'])
  used=c.execute("SELECT count(*) FROM marketing_deliveries WHERE account_id=? AND started>=? AND status IN ('sending','sent','failed','uncertain')",(id,day_start)).fetchone()[0]
  if used>=effective_limit:continue
  for job in c.execute('SELECT * FROM marketing_deliveries WHERE campaign_id=? AND status="pending" ORDER BY id',(run['campaign_id'],)).fetchall():
   valid=True
   if job['group_id']:
    g=c.execute('SELECT * FROM marketing_groups WHERE id=? AND account_id=?',(job['group_id'],id)).fetchone();valid=bool(g and g['authorized'] and g['available'])
   else:
    m=c.execute('SELECT m.status,c.* FROM marketing_consents m JOIN customers c ON c.id=m.customer_id WHERE m.customer_id=? AND m.channel=?',(job['customer_id'],run['channel'])).fetchone()
    valid=bool(m and job['customer_id'] not in master_customer_ids(c) and m['status']=='opted_in' and not m['archived'] and not m['blocked'] and (run['audience']=='all' or customer_status(m)==run['audience']) and matches(c,m,parse_filters(run['audience_filters'])))
    valid=valid and not c.execute('SELECT 1 FROM marketing_suppressions WHERE channel=? AND peer IN (?,?)',(run['channel'],job['peer'],'conn:'+str(id)+':'+job['peer'])).fetchone()
   if not valid:c.execute('UPDATE marketing_deliveries SET status="skipped",error="Permissão ou disponibilidade alterada" WHERE id=?',(job['id'],));continue
   c.execute('UPDATE marketing_deliveries SET status="sending",started=? WHERE id=?',(now,job['id']))
   c.execute('UPDATE campaign_runs SET next_at=? WHERE campaign_id=?',(now+pace(run['interval'],run['humanize']),run['campaign_id']))
   c.execute('INSERT INTO marketing_account_clock VALUES(?,?) ON CONFLICT(account_id) DO UPDATE SET next_at=excluded.next_at',(id,now+pace(effective_interval,run['humanize'])))
   name=''
   if job['customer_id']:
    row=c.execute('SELECT name FROM customers WHERE id=?',(job['customer_id'],)).fetchone();name=row['name'] if row else ''
   text=render(run['content'],name)
   if not job['group_id']:text+='\n\nShelby Systems · Para deixar de receber promoções, envie SAIR.'
   return {'id':job['id'],'peer':job['peer'],'payload':{'text':text,'options':[]}}
  complete(c,run['campaign_id'])
 return None

def register(app,admin,worker):
 ui=APIRouter(prefix='/api/ui/marketing',dependencies=[Depends(admin)])
 @ui.post('/campaigns/{cid}/audience')
 def preview(cid:int,b:Schedule):
  with db() as c:
   r=c.execute('SELECT * FROM marketing_campaigns WHERE id=?',(cid,)).fetchone()
   if not r:raise HTTPException(404)
   acc=account(c,b.account_id)
   if acc['channel']!=r['channel']:raise HTTPException(409,'Canal diferente da campanha')
   return {'eligible':len(recipients(c,r,acc,b.target,b.groups))}
 @ui.post('/campaigns/{cid}/schedule')
 def schedule(cid:int,b:Schedule,s=Depends(admin)):
  if not b.confirmed:raise HTTPException(422,'Confirme a prévia e a autorização do público')
  if b.hour_end<=b.hour_start or any(x<0 or x>6 for x in b.weekdays):raise HTTPException(422,'Horários ou dias inválidos')
  with db() as c:
   c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM marketing_campaigns WHERE id=?',(cid,)).fetchone()
   if not r or r['status']!='draft':raise HTTPException(409,'Apenas rascunhos podem iniciar um novo envio')
   acc=account(c,b.account_id)
   if acc['channel']!=r['channel'] or acc['purpose']=='attendance':raise HTTPException(409,'Escolha uma conexão de Marketing compatível')
   if not acc['enabled'] or not acc['marketing']:raise HTTPException(409,'Ative Marketing nesta conta em Bots e serviços')
   targets=recipients(c,r,acc,b.target,b.groups)
   if not targets:raise HTTPException(409,'Nenhum destinatário autorizado nesta conexão')
   c.execute('INSERT INTO campaign_runs(campaign_id,account_id,start_at,interval,daily_limit,hour_start,hour_end,weekdays,target,status,humanize,warmup,optout_guard) VALUES(?,?,?,?,?,?,?,?,?,"running",?,?,?)',(cid,acc['id'],b.start_at or time.time(),b.interval,b.daily_limit,b.hour_start,b.hour_end,json.dumps(sorted(set(b.weekdays))),b.target,int(b.humanize),int(b.warmup),int(b.optout_guard)))
   c.executemany('INSERT INTO marketing_deliveries(campaign_id,account_id,peer,customer_id,group_id) VALUES(?,?,?,?,?)',[(cid,acc['id'],x['peer'],x['customer_id'],x['group_id']) for x in targets])
   c.execute('UPDATE marketing_campaigns SET status="running",updated=? WHERE id=?',(time.time(),cid));audit(c,str(s['admin_id']),'campaign_scheduled',cid)
   return {'ok':True,'recipients':len(targets)}
 @ui.get('/campaigns/{cid}/report')
 def report(cid:int):
  with db() as c:
   run=c.execute('SELECT * FROM campaign_runs WHERE campaign_id=?',(cid,)).fetchone()
   if run:
    expire_stale(c,run['account_id'],time.time())
    run=c.execute('SELECT * FROM campaign_runs WHERE campaign_id=?',(cid,)).fetchone()
   return {'run':dict(run) if run else None,'counts':{r['status']:r['n'] for r in c.execute('SELECT status,count(*) AS n FROM marketing_deliveries WHERE campaign_id=? GROUP BY status',(cid,))},'items':[dict(r) for r in c.execute('SELECT id,peer,status,started,sent,error FROM marketing_deliveries WHERE campaign_id=? ORDER BY id DESC LIMIT 100',(cid,))]}
 @ui.post('/campaigns/{cid}/run')
 def control(cid:int,b:RunAction,s=Depends(admin)):
  with db() as c:
   r=c.execute('SELECT * FROM campaign_runs WHERE campaign_id=?',(cid,)).fetchone()
   if not r or r['status'] not in ['running','paused']:raise HTTPException(409,'Campanha não está em execução ou pausada')
   state={'pause':'paused','resume':'running','cancel':'cancelled'}[b.action]
   c.execute('UPDATE campaign_runs SET status=? WHERE campaign_id=?',(state,cid));c.execute('UPDATE marketing_campaigns SET status=? WHERE id=?',(state,cid))
   if state=='cancelled':c.execute('UPDATE marketing_deliveries SET status="skipped",error="Campanha cancelada" WHERE campaign_id=? AND status="pending"',(cid,))
   audit(c,str(s['admin_id']),'campaign_'+b.action,cid)
  return {'ok':True}
 internal=APIRouter(prefix='/internal/accounts',dependencies=[Depends(worker)])
 @internal.get('/{id}/marketing/next')
 def next_message(id:int):
  with db() as c:c.execute('BEGIN IMMEDIATE');r=claim(c,id);return [r] if r else []
 @internal.post('/{id}/marketing/{mid}/ack')
 def acknowledge(id:int,mid:int,b:Ack):
  with db() as c:
   c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM marketing_deliveries WHERE id=? AND account_id=?',(mid,id)).fetchone()
   if not r:raise HTTPException(404)
   if r['status'] not in ['sending','uncertain']:return {'ok':True}
   c.execute('UPDATE marketing_deliveries SET status=?,sent=?,error=? WHERE id=?',('sent' if b.success else 'failed',time.time() if b.success else 0,b.error if not b.success else '',mid))
   if not b.success:
    c.execute('UPDATE campaign_runs SET status="paused" WHERE campaign_id=?',(r['campaign_id'],));c.execute('UPDATE marketing_campaigns SET status="paused" WHERE id=?',(r['campaign_id'],))
   else:complete(c,r['campaign_id'])
  return {'ok':True}
 app.include_router(ui);app.include_router(internal)
