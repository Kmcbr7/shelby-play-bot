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
# Proteções reforçadas para grupos (anti-spam/anti-banimento): ritmo bem mais
# lento que contatos, teto diário próprio menor e pausa longa entre campanhas
# no mesmo grupo. Valem no servidor, mesmo se a tela pedir menos.
GROUP_INTERVAL_MIN=600  # no mínimo 10 min entre postagens em grupos/canais
GROUP_DAILY_LIMIT=10    # no máximo 10 grupos por dia por conexão
GROUP_COOLDOWN=72*3600  # mesmo grupo só recebe campanha a cada 72h
GROUP_FOOTER='\n\nShelby Systems · Divulgação autorizada pelo administrador do grupo. Se não quiser mais divulgações aqui, o administrador pode enviar SAIR neste grupo.'
CHANNEL_FOOTER='\n\nShelby Systems · Divulgação autorizada pelo administrador do canal.'
# Piso de ritmo para contatos (WhatsApp e Telegram): nunca menos de 3 min
# entre pessoas, mesmo se a tela pedir menos (1 min é rápido demais e
# arrisca o número). Padrões sugeridos: 5 min contatos, 15 min grupos,
# sempre com variação aleatória e pausa longa a cada poucos envios.
# Loop/repetição só a partir de 7 dias, para não cansar o público.
PEOPLE_INTERVAL_MIN=180
PEOPLE_INTERVAL_DEFAULT=300
GROUP_INTERVAL_DEFAULT=900
PAUSE_EVERY_DEFAULT=8     # a cada 8 envios, descanso longo
PAUSE_MINUTES_DEFAULT=20  # descanso padrão (configurável, piso 10 min)
PAUSE_MINUTES_MIN=10
PEOPLE_COOLDOWN=72*3600  # mesma pessoa só recebe campanha a cada 72h
REPEAT_MIN_DAYS=7
# Modo moderado: conexão que TAMBÉM atende (purpose='both') é o número
# principal do dono, então o marketing nela anda bem mais devagar que na
# conexão exclusiva de Marketing (purpose='marketing', limites acima).
# Tudo travado aqui no servidor: vale mesmo se a tela pedir mais rápido
# ou maior, e vale também no claim de campanhas já agendadas.
MODERATE_DAILY_LIMIT=30        # teto duro do dia (exclusiva: padrão 100)
MODERATE_PEOPLE_INTERVAL_MIN=600     # mínimo 10 min entre contatos (exclusiva: 3)
MODERATE_PEOPLE_INTERVAL_DEFAULT=900 # padrão 15 min (exclusiva: 5)
MODERATE_GROUP_INTERVAL_MIN=1800     # mínimo 30 min entre grupos (exclusiva: 10)
MODERATE_GROUP_INTERVAL_DEFAULT=2700 # padrão 45 min (exclusiva: 15)
MODERATE_GROUP_DAILY_LIMIT=3         # máx. 3 grupos/dia (exclusiva: 10)
MODERATE_PAUSE_EVERY_MAX=5           # pausa longa no máximo a cada 5 envios (exclusiva: padrão 8)
MODERATE_PAUSE_MINUTES_MIN=30        # pausa de no mínimo 30 min (exclusiva: piso 10, padrão 20)
def is_moderate(acc):
 return (acc.get('purpose') if isinstance(acc,dict) else None)=='both'
def mode_limits(acc):
 """Limites do modo da conexão, para a tela mostrar e o servidor travar."""
 if is_moderate(acc):
  return {'mode':'moderado','daily_limit':MODERATE_DAILY_LIMIT,
   'people_interval_min':MODERATE_PEOPLE_INTERVAL_MIN,'people_interval_default':MODERATE_PEOPLE_INTERVAL_DEFAULT,
   'group_interval_min':MODERATE_GROUP_INTERVAL_MIN,'group_interval_default':MODERATE_GROUP_INTERVAL_DEFAULT,
   'group_daily_limit':MODERATE_GROUP_DAILY_LIMIT,'pause_every_max':MODERATE_PAUSE_EVERY_MAX,
   'pause_minutes_min':MODERATE_PAUSE_MINUTES_MIN}
 return {'mode':'exclusivo','daily_limit':100,
   'people_interval_min':PEOPLE_INTERVAL_MIN,'people_interval_default':PEOPLE_INTERVAL_DEFAULT,
   'group_interval_min':GROUP_INTERVAL_MIN,'group_interval_default':GROUP_INTERVAL_DEFAULT,
   'group_daily_limit':GROUP_DAILY_LIMIT,'pause_every_max':50,
   'pause_minutes_min':PAUSE_MINUTES_MIN}
def group_footer(row):
 try:kind=row['kind']
 except Exception:kind='group'
 return CHANNEL_FOOTER if kind=='channel' else GROUP_FOOTER
SCHEMA='''
CREATE TABLE IF NOT EXISTS campaign_runs(campaign_id INTEGER PRIMARY KEY REFERENCES marketing_campaigns(id),account_id INTEGER REFERENCES service_accounts(id),start_at REAL,interval INTEGER,daily_limit INTEGER,hour_start INTEGER,hour_end INTEGER,weekdays TEXT,target TEXT,status TEXT,next_at REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS marketing_deliveries(id INTEGER PRIMARY KEY,campaign_id INTEGER REFERENCES marketing_campaigns(id),account_id INTEGER REFERENCES service_accounts(id),peer TEXT,customer_id INTEGER,group_id INTEGER,status TEXT DEFAULT 'pending',started REAL DEFAULT 0,sent REAL DEFAULT 0,error TEXT DEFAULT '',UNIQUE(campaign_id,peer));
CREATE TABLE IF NOT EXISTS marketing_account_clock(account_id INTEGER PRIMARY KEY REFERENCES service_accounts(id),next_at REAL DEFAULT 0);
'''
class Schedule(BaseModel):
 account_id:int=Field(gt=0)
 start_at:float=Field(default=0,ge=0)
 interval:int=Field(default=PEOPLE_INTERVAL_DEFAULT,ge=30,le=86400)
 interval_minutes:float|None=Field(default=None,ge=0.5,le=1440)
 people_interval_minutes:float|None=Field(default=None,ge=0.5,le=1440)
 group_interval_minutes:float|None=Field(default=None,ge=0.5,le=1440)
 pause_every:int=Field(default=PAUSE_EVERY_DEFAULT,ge=3,le=50)
 pause_minutes:float=Field(default=PAUSE_MINUTES_DEFAULT,ge=1,le=180)
 repeat_days:int=Field(default=0,ge=0,le=365)
 daily_limit:int=Field(default=100,ge=1,le=1000)
 hour_start:int=Field(default=8,ge=0,le=23)
 hour_end:int=Field(default=20,ge=1,le=24)
 weekdays:list[int]=Field(default=[0,1,2,3,4,5],min_length=1,max_length=7)
 target:Literal['people','groups','both']='people'
 groups:list[int]=Field(default=[],max_length=2000)
 contacts:list[int]=Field(default=[],max_length=5000)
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
def pace(interval,humanize=True):
 # Variação aleatória sempre: intervalo cravado parece robô. O piso já
 # foi aplicado antes; aqui só alonga (+0% a +80%), nunca encurta.
 return int(interval*random.uniform(1.0,1.8)) if humanize else int(interval)
def ensure_run_columns(c):
 # Colunas do ritmo humano sem depender de migração externa.
 try:cols={r[1] for r in c.execute('PRAGMA table_info(campaign_runs)')}
 except Exception:return
 for col,default in (('group_interval',GROUP_INTERVAL_DEFAULT),('pause_every',PAUSE_EVERY_DEFAULT),('pause_minutes',PAUSE_MINUTES_DEFAULT)):
  if cols and col not in cols:c.execute(f'ALTER TABLE campaign_runs ADD COLUMN {col} INTEGER DEFAULT {default}')
def warmup_limit(acc,now):
 since=acc.get('marketing_since') or now
 days=max(0,int((now-since)//86400))
 # Aquecimento da que também atende é mais lento e para no teto moderado:
 # 10 no 1º dia, +5/dia, nunca acima de 30. Exclusiva: 20 + 15/dia.
 if is_moderate(acc):return min(MODERATE_DAILY_LIMIT,10+5*days)
 return 20+15*days
def optout_tripped(c,run):
 if not run['optout_guard']:return False
 sent=c.execute('SELECT peer FROM marketing_deliveries WHERE campaign_id=? AND status="sent" AND customer_id IS NOT NULL',(run['campaign_id'],)).fetchall()
 if len(sent)<10:return False
 peers=[r['peer'] for r in sent];channel=run['channel'];acc=run['account_id']
 marks=','.join('?' for _ in peers)
 outs=c.execute(f'SELECT count(DISTINCT peer) FROM marketing_suppressions WHERE channel=? AND created>=? AND (peer IN ({marks}) OR peer IN ({marks}))',(channel,run['start_at'],*peers,*['conn:'+str(acc)+':'+p for p in peers])).fetchone()[0]
 return outs>=max(3,len(peers)*0.05)

def group_problem(c,acc,row,now=None):
 """Motivo pelo qual um grupo selecionado não pode receber agora (ou '')."""
 now=now if now is not None else time.time()
 if not row['available']:return 'não está mais disponível nesta conexão'
 if not row['authorized']:return 'sem autorização registrada do administrador'
 if c.execute('SELECT 1 FROM marketing_suppressions WHERE channel=? AND peer IN (?,?)',(acc['channel'],row['peer'],'conn:'+str(acc['id'])+':'+row['peer'])).fetchone():return 'pediu para sair (SAIR) e está descadastrado'
 # Cooldown pelo peer do grupo, não pela linha da conexão: o mesmo grupo
 # existe como uma linha por conexão (marketing_groups é por account_id),
 # e sem isso ele receberia de novo pela outra conexão dentro das 72h.
 # O canal entra na conta para peer igual em canal diferente não colidir.
 recent=c.execute("""SELECT max(d.sent) FROM marketing_deliveries d
   JOIN marketing_groups g ON g.id=d.group_id
   JOIN service_accounts a ON a.id=g.account_id
   WHERE g.peer=? AND a.channel=? AND d.status='sent' AND d.sent>?""",(row['peer'],acc['channel'],now-GROUP_COOLDOWN)).fetchone()[0]
 if recent:return 'já recebeu campanha nas últimas 72h (pausa anti-spam)'
 return ''

def group_selection(c,acc,groups):
 """Só os grupos escolhidos manualmente, conferidos um a um."""
 if not groups:raise HTTPException(422,'Escolha ao menos um grupo')
 rows=c.execute('SELECT * FROM marketing_groups WHERE account_id=? AND id IN ('+','.join('?' for _ in groups)+')',(acc['id'],*groups)).fetchall()
 if len(rows)!=len(set(groups)):raise HTTPException(409,'Um grupo selecionado não pertence a esta conexão')
 ok=[];problems=[]
 for r in rows:
  why=group_problem(c,acc,r)
  if why:problems.append(r['name']+': '+why)
  else:ok.append({'peer':r['peer'],'customer_id':None,'group_id':r['id']})
 return ok,problems

def _contact_rows(c,acc):
 """Contatos da conexão com consentimento e última conversa conhecida."""
 prefix='conn:'+str(acc['id'])+':'
 # WhatsApp: quem falou com o número principal tem identidade sem o
 # prefixo conn:<id>: e o telefone é o mesmo destino nesta conexão.
 # Sem isso, contato autorizado/selecionado sumia da lista. Identidade
 # de outra conexão extra (conn:<outra>:) continua fora. No Telegram
 # cada bot só fala com quem iniciou conversa com ele: só conn:<id>:.
 scope="i.peer LIKE ?" if acc['channel']=='telegram' else "(i.peer LIKE ? OR i.peer NOT LIKE 'conn:%')"
 rows=c.execute(f"""SELECT c.*,i.peer,m.status consent_status,
   (SELECT max(cv.last_seen) FROM conversations cv
     WHERE cv.channel=i.channel AND cv.peer IN (i.peer,substr(i.peer,?))) last_seen
  FROM identities i JOIN customers c ON c.id=i.customer_id
  LEFT JOIN marketing_consents m ON m.customer_id=c.id AND m.channel=i.channel
  WHERE i.channel=? AND {scope}""",(len(prefix)+1,acc['channel'],prefix+'%')).fetchall()
 result={}
 for r in rows:
  # Uma pessoa pode ter mais de uma identidade na conexão; fica a conversa
  # mais recente e um único destino.
  old=result.get(r['id'])
  if not old or (r['last_seen'] or 0)>(old['last_seen'] or 0):result[r['id']]=r
 return result

def _contact_problem(c,campaign,acc,row,now=None):
 now=now if now is not None else time.time()
 if row['id'] in master_customer_ids(c):return 'é o contato do dono e fica fora das campanhas'
 if row['archived']:return 'está arquivado'
 if row['blocked']:return 'está bloqueado'
 if row['consent_status']!='opted_in':return 'não autorizou promoções neste canal'
 peer=row['peer'].split(':',2)[2] if row['peer'].startswith('conn:') else row['peer']
 if c.execute('SELECT 1 FROM marketing_suppressions WHERE channel=? AND peer IN (?,?)',(acc['channel'],peer,row['peer'])).fetchone():return 'pediu para sair (SAIR) e está descadastrado'
 if campaign is not None:
  if campaign['audience']!='all' and customer_status(row)!=campaign['audience']:return 'não está no público escolhido para esta campanha'
  if not matches(c,row,parse_filters(campaign['audience_filters'] if 'audience_filters' in campaign.keys() else None)):return 'não tem todas as etiquetas escolhidas'
 recent=c.execute("SELECT max(sent) FROM marketing_deliveries WHERE customer_id=? AND status='sent' AND sent>? AND campaign_id<>?",(row['id'],now-PEOPLE_COOLDOWN,(campaign.get('id',-1) if isinstance(campaign,dict) else campaign['id']) if campaign is not None else -1)).fetchone()[0]
 if recent:return 'já recebeu campanha nas últimas 72h (pausa anti-spam)'
 return ''

def authorized_contacts(c,acc,now=None):
 """Só quem pode receber: autorizado, sem SAIR e fora da pausa de 72h.

 Ordena do contato sem conversa há mais tempo para o mais recente, para
 facilitar campanhas de reativação sem marcar ninguém automaticamente.
 """
 now=now if now is not None else time.time();contacts=[];hidden=0
 for row in _contact_rows(c,acc).values():
  why=_contact_problem(c,None,acc,row,now)
  # Só o dono fica fora da lista. Quem não autorizou, pediu SAIR ou
  # está na pausa aparece com o motivo e a caixinha bloqueada: contato
  # selecionado/conhecido não some sem explicação.
  if row['id'] in master_customer_ids(c):hidden+=1;continue
  last=row['last_seen'] or 0
  contacts.append({'id':row['id'],'name':row['name'],'authorized':not why,
   'reason':why,'last_seen':last,'days_since':int((now-last)//86400) if last else None})
 contacts.sort(key=lambda x:(x['last_seen'] or 0,x['name'].lower()))
 limits=mode_limits(acc)
 local=datetime.fromtimestamp(now,TZ);day_start=local.replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
 sent_today=c.execute("SELECT count(*) FROM marketing_deliveries WHERE account_id=? AND started>=? AND status IN ('sending','sent','failed','uncertain')",(acc['id'],day_start)).fetchone()[0]
 clock=c.execute('SELECT next_at FROM marketing_account_clock WHERE account_id=?',(acc['id'],)).fetchone() if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='marketing_account_clock'").fetchone() else None
 return {'contacts':contacts,'hidden':hidden,'cooldown_hours':PEOPLE_COOLDOWN//3600,
         'interval_min':limits['people_interval_min'],'limits':limits,
         'sent_today':sent_today,'remaining_today':max(0,limits['daily_limit']-sent_today),
         'next_at':clock[0] if clock else 0,'mode':limits['mode']}

def people_selection(c,campaign,acc,contacts):
 """Só os contatos marcados manualmente; nenhum entra por público sozinho."""
 if not contacts:raise HTTPException(422,'Escolha ao menos um contato autorizado')
 rows=_contact_rows(c,acc);ok=[];problems=[]
 for customer_id in dict.fromkeys(contacts):
  row=rows.get(customer_id)
  if not row:problems.append(f'Contato {customer_id}: não pertence a esta conexão');continue
  why=_contact_problem(c,campaign,acc,row)
  if why:problems.append(row['name']+': '+why)
  else:ok.append({'peer':row['peer'].split(':',2)[2] if row['peer'].startswith('conn:') else row['peer'],'customer_id':row['id'],'group_id':None})
 return ok,problems

def people_recipients(c,campaign,acc,contacts=None):
 return people_selection(c,campaign,acc,contacts or [])[0]

def recipients(c,campaign,acc,target,groups,contacts=None,strict=True):
 """Contatos marcados, grupos selecionados ou ambos. strict=False só para prévia."""
 people=[];chosen=[];problems=[]
 if target in ('people','both'):
  people,people_problems=people_selection(c,campaign,acc,contacts or [])
  problems+=people_problems
  if people_problems and strict:raise HTTPException(409,'Contato(s) fora do envio: '+'; '.join(people_problems))
 if target in ('groups','both'):
  chosen,problems=group_selection(c,acc,groups)
  if problems and strict:raise HTTPException(409,'Grupo(s) fora do envio: '+'; '.join(problems))
 result={x['peer']:x for x in people+chosen}
 return {'targets':list(result.values()),'people':len(people),'groups':len(chosen),'problems':problems}

def complete(c,cid,now=None):
 now=now if now is not None else time.time()
 pending=c.execute('SELECT count(*) FROM marketing_deliveries WHERE campaign_id=? AND status IN ("pending","sending")',(cid,)).fetchone()[0]
 if not pending:
  run=c.execute('SELECT * FROM campaign_runs WHERE campaign_id=?',(cid,)).fetchone()
  repeat=int(run['repeat_days'] or 0) if run and 'repeat_days' in run.keys() else 0
  if repeat>=REPEAT_MIN_DAYS and run['status']=='running':
   # Loop: reagenda o próximo ciclo. Consentimento, SAIR, autorização e
   # cooldown de grupo são revalidados no claim de cada envio do novo ciclo.
   last_sent=c.execute("SELECT max(sent) FROM marketing_deliveries WHERE campaign_id=?",(cid,)).fetchone()[0] or 0
   # Ciclo atrasado não reenvia no mesmo dia: pelo menos 3 dias após o
   # último envio (cooldown de grupo de 72h continua valendo no claim).
   nxt=max(now,run['start_at']+repeat*86400,last_sent+3*86400)
   # Preserva sent: é o histórico que alimenta o cooldown de 72h do grupo.
   c.execute("UPDATE marketing_deliveries SET status='pending',started=0,error='' WHERE campaign_id=? AND status IN ('sent','skipped')",(cid,))
   c.execute('UPDATE campaign_runs SET start_at=?,next_at=?,cycles=COALESCE(cycles,0)+1 WHERE campaign_id=?',(nxt,nxt,cid))
   audit(c,'sistema','campaign_loop_rescheduled',cid);return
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
 now=now if now is not None else time.time();ensure_run_columns(c);acc=account(c,id)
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
  limits=mode_limits(acc)
  effective_limit=min(run['daily_limit'],policy[0] or run['daily_limit'])
  # Teto do modo vale no claim também: campanha agendada antes (ou com a
  # conexão virando Atendimento + Marketing depois) não escapa do moderado.
  if is_moderate(acc):effective_limit=min(effective_limit,MODERATE_DAILY_LIMIT)
  if run['warmup']:effective_limit=min(effective_limit,warmup_limit(acc,now))
  if optout_tripped(c,run):
   c.execute('UPDATE campaign_runs SET status="paused" WHERE campaign_id=?',(run['campaign_id'],));c.execute('UPDATE marketing_campaigns SET status="paused" WHERE id=?',(run['campaign_id'],))
   audit(c,'sistema','campaign_optout_guard',run['campaign_id']);continue
  effective_interval=max(run['interval'],policy[1] or run['interval'])
  used=c.execute("SELECT count(*) FROM marketing_deliveries WHERE account_id=? AND started>=? AND status IN ('sending','sent','failed','uncertain')",(id,day_start)).fetchone()[0]
  if used>=effective_limit:continue
  groups_today=c.execute("SELECT count(*) FROM marketing_deliveries WHERE account_id=? AND group_id IS NOT NULL AND started>=? AND status IN ('sending','sent','failed','uncertain')",(id,day_start)).fetchone()[0]
  for job in c.execute('SELECT * FROM marketing_deliveries WHERE campaign_id=? AND status="pending" ORDER BY id',(run['campaign_id'],)).fetchall():
   valid=True
   if job['group_id']:
    if groups_today>=limits['group_daily_limit']:continue  # teto de grupos do dia: espera amanhã, contatos seguem
    g=c.execute('SELECT * FROM marketing_groups WHERE id=? AND account_id=?',(job['group_id'],id)).fetchone()
    # Outra conexão postando neste mesmo grupo agora: espera, não duplica.
    if g and c.execute("""SELECT 1 FROM marketing_deliveries d JOIN marketing_groups og ON og.id=d.group_id
      WHERE og.peer=? AND d.status='sending' AND d.campaign_id<>?""",(g['peer'],run['campaign_id'])).fetchone():continue
    valid=bool(g) and not group_problem(c,acc,g,now)
   else:
    m=c.execute('SELECT m.status,c.* FROM marketing_consents m JOIN customers c ON c.id=m.customer_id WHERE m.customer_id=? AND m.channel=?',(job['customer_id'],run['channel'])).fetchone()
    valid=bool(m and job['customer_id'] not in master_customer_ids(c) and m['status']=='opted_in' and not m['archived'] and not m['blocked'] and (run['audience']=='all' or customer_status(m)==run['audience']) and matches(c,m,parse_filters(run['audience_filters'])))
    valid=valid and not c.execute('SELECT 1 FROM marketing_suppressions WHERE channel=? AND peer IN (?,?)',(run['channel'],job['peer'],'conn:'+str(id)+':'+job['peer'])).fetchone()
    valid=valid and not c.execute("SELECT 1 FROM marketing_deliveries WHERE customer_id=? AND status='sent' AND sent>? AND campaign_id<>?",(job['customer_id'],now-PEOPLE_COOLDOWN,run['campaign_id'])).fetchone()
    # Duas conexões disparando juntas: se a outra já está enviando para a
    # mesma pessoa agora, esta espera (o sent dela entra no cooldown).
    if valid and c.execute("SELECT 1 FROM marketing_deliveries WHERE customer_id=? AND status='sending' AND campaign_id<>?",(job['customer_id'],run['campaign_id'])).fetchone():continue
   if not valid:c.execute('UPDATE marketing_deliveries SET status="skipped",error="Permissão ou disponibilidade alterada" WHERE id=?',(job['id'],));continue
   stored_group=run['group_interval'] if 'group_interval' in run.keys() and run['group_interval'] else limits['group_interval_default']
   job_interval=max(stored_group,limits['group_interval_min']) if job['group_id'] else max(effective_interval,limits['people_interval_min'])
   wait=pace(job_interval,True)
   # Pausa humana longa a cada poucos envios no dia (contatos e grupos).
   # No moderado ela vem mais cedo (a cada 5 no máximo) e dura mais (30+).
   pause_every=int(run['pause_every']) if 'pause_every' in run.keys() and run['pause_every'] else PAUSE_EVERY_DEFAULT
   pause_minutes=int(run['pause_minutes']) if 'pause_minutes' in run.keys() and run['pause_minutes'] else PAUSE_MINUTES_DEFAULT
   pause_every=min(pause_every,limits['pause_every_max'])
   if (used+1)%max(3,pause_every)==0:wait+=max(limits['pause_minutes_min'],pause_minutes)*60
   c.execute('UPDATE marketing_deliveries SET status="sending",started=? WHERE id=?',(now,job['id']))
   c.execute('UPDATE campaign_runs SET next_at=? WHERE campaign_id=?',(now+wait,run['campaign_id']))
   c.execute('INSERT INTO marketing_account_clock VALUES(?,?) ON CONFLICT(account_id) DO UPDATE SET next_at=excluded.next_at',(id,now+wait))
   name=''
   if job['customer_id']:
    row=c.execute('SELECT name FROM customers WHERE id=?',(job['customer_id'],)).fetchone();name=row['name'] if row else ''
   text=render(run['content'],name)
   text+=(group_footer(g) if job['group_id'] else '\n\nShelby Systems · Para deixar de receber promoções, envie SAIR.')
   return {'id':job['id'],'peer':job['peer'],'payload':{'text':text,'options':[]}}
  complete(c,run['campaign_id'])
 return None

def register(app,admin,worker):
 ui=APIRouter(prefix='/api/ui/marketing',dependencies=[Depends(admin)])
 @ui.get('/contacts')
 def contacts(account_id:int):
  with db() as c:
   acc=account(c,account_id)
   if acc['purpose'] not in ('marketing','both'):raise HTTPException(409,'Escolha uma conexão de Marketing')
   return authorized_contacts(c,acc)
 @ui.post('/campaigns/{cid}/audience')
 def preview(cid:int,b:Schedule):
  with db() as c:
   r=c.execute('SELECT * FROM marketing_campaigns WHERE id=?',(cid,)).fetchone()
   if not r:raise HTTPException(404)
   acc=account(c,b.account_id)
   if acc['channel']!=r['channel'] or acc['purpose'] not in ('marketing','both'):raise HTTPException(409,'Escolha uma conexão de Marketing compatível')
   limits=mode_limits(acc)
   found=recipients(c,r,acc,b.target,b.groups,b.contacts,strict=False)
   return {'eligible':len(found['targets']),'people':found['people'],'groups':found['groups'],'problems':found['problems'],'mode':limits['mode'],'limits':limits,'group_protections':{'interval_min':limits['group_interval_min'],'interval_default':limits['group_interval_default'],'daily_limit':limits['group_daily_limit'],'cooldown_hours':GROUP_COOLDOWN//3600},'people_interval_min':limits['people_interval_min'],'people_interval_default':limits['people_interval_default'],'pause_every_default':min(PAUSE_EVERY_DEFAULT,limits['pause_every_max']),'pause_minutes_default':max(PAUSE_MINUTES_DEFAULT,limits['pause_minutes_min']),'people_cooldown_hours':PEOPLE_COOLDOWN//3600,'repeat_min_days':REPEAT_MIN_DAYS,'channel':acc['channel']}
 @ui.post('/campaigns/{cid}/schedule')
 def schedule(cid:int,b:Schedule,s=Depends(admin)):
  if not b.confirmed:raise HTTPException(422,'Confirme a prévia e a autorização do público')
  if b.hour_end<=b.hour_start or any(x<0 or x>6 for x in b.weekdays):raise HTTPException(422,'Horários ou dias inválidos')
  if b.repeat_days and b.repeat_days<REPEAT_MIN_DAYS:raise HTTPException(422,'Loop só a partir de 7 dias entre ciclos, para não cansar o público')
  with db() as c:
   c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM marketing_campaigns WHERE id=?',(cid,)).fetchone()
   if not r or r['status']!='draft':raise HTTPException(409,'Apenas rascunhos podem iniciar um novo envio')
   acc=account(c,b.account_id)
   if acc['channel']!=r['channel'] or acc['purpose'] not in ('marketing','both'):raise HTTPException(409,'Escolha uma conexão de Marketing compatível')
   if not acc['enabled'] or not acc['marketing']:raise HTTPException(409,'Ative Marketing nesta conta em Bots e serviços')
   found=recipients(c,r,acc,b.target,b.groups,b.contacts);targets=found['targets']
   if not targets:raise HTTPException(409,'Nenhum destinatário autorizado nesta conexão')
   # Ritmo humano não é opcional: variação aleatória, aquecimento e
   # freio de SAIR sempre ligados. Pisos no servidor por modo: exclusiva
   # contatos 3 min / grupos 10 min / pausa 10 min; moderado (a conexão
   # que também atende) contatos 10 min / grupos 30 min / pausa 30 min,
   # teto de 30/dia e pausa longa a cada 5 envios no máximo — mesmo se a
   # tela pedir mais rápido ou maior.
   ensure_run_columns(c)
   humanize=True;warmup=True;optout_guard=True
   limits=mode_limits(acc)
   asked_people=b.people_interval_minutes if b.people_interval_minutes is not None else b.interval_minutes
   if asked_people is not None:interval=int(round(asked_people*60))
   elif is_moderate(acc) and b.interval<=PEOPLE_INTERVAL_DEFAULT:interval=MODERATE_PEOPLE_INTERVAL_DEFAULT
   else:interval=b.interval
   interval=max(interval,limits['people_interval_min'])
   group_interval=max(int(round(b.group_interval_minutes*60)) if b.group_interval_minutes is not None else limits['group_interval_default'],limits['group_interval_min'])
   pause_every=max(3,min(limits['pause_every_max'],b.pause_every));pause_minutes=int(max(limits['pause_minutes_min'],min(180,b.pause_minutes)))
   daily_limit=min(b.daily_limit,limits['daily_limit']) if is_moderate(acc) else b.daily_limit
   c.execute('INSERT INTO campaign_runs(campaign_id,account_id,start_at,interval,daily_limit,hour_start,hour_end,weekdays,target,status,humanize,warmup,optout_guard,repeat_days,group_interval,pause_every,pause_minutes) VALUES(?,?,?,?,?,?,?,?,?,"running",?,?,?,?,?,?,?)',(cid,acc['id'],b.start_at or time.time(),interval,daily_limit,b.hour_start,b.hour_end,json.dumps(sorted(set(b.weekdays))),b.target,int(humanize),int(warmup),int(optout_guard),b.repeat_days,group_interval,pause_every,pause_minutes))
   c.executemany('INSERT INTO marketing_deliveries(campaign_id,account_id,peer,customer_id,group_id) VALUES(?,?,?,?,?)',[(cid,acc['id'],x['peer'],x['customer_id'],x['group_id']) for x in targets])
   c.execute('UPDATE marketing_campaigns SET status="running",updated=? WHERE id=?',(time.time(),cid));audit(c,str(s['admin_id']),'campaign_scheduled',cid)
   return {'ok':True,'recipients':len(targets),'people':found['people'],'groups':found['groups'],'mode':limits['mode'],'daily_limit':daily_limit,'interval':interval,'group_interval':group_interval,'pause_every':pause_every,'pause_minutes':pause_minutes,'repeat_days':b.repeat_days,'channel':acc['channel']}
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
