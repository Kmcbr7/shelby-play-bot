"""Marketing isolado: consentimentos, rascunhos e simulação, sem disparos."""
import time,re,json
import unicodedata
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from .db import db, audit
from .panel_api import customer_status
from .segmentation import parse_filters,matches
from .master import master_customer_ids

SCHEMA = '''
CREATE TABLE IF NOT EXISTS marketing_campaigns(id INTEGER PRIMARY KEY,title TEXT NOT NULL,channel TEXT NOT NULL,audience TEXT NOT NULL,content TEXT NOT NULL,status TEXT DEFAULT 'draft',created REAL,updated REAL);
CREATE TABLE IF NOT EXISTS marketing_consents(customer_id INTEGER REFERENCES customers(id) ON DELETE CASCADE,channel TEXT,status TEXT,source TEXT,updated REAL,PRIMARY KEY(customer_id,channel));
CREATE TABLE IF NOT EXISTS marketing_suppressions(channel TEXT,peer TEXT,created REAL,PRIMARY KEY(channel,peer));
'''

class Campaign(BaseModel):
    title: str = Field(min_length=3,max_length=100)
    channel: Literal['whatsapp','telegram']
    audience: Literal['all','active','expired','prospect'] = 'all'
    content: str = Field(min_length=5,max_length=3000)
    audience_filters: dict = Field(default_factory=dict)

class Consent(BaseModel):
    customer_id: int = Field(gt=0)
    channel: Literal['whatsapp','telegram']
    status: Literal['opted_in','opted_out']
    source: str = Field(min_length=10,max_length=500)
    confirmed: bool = False

class ScoreBody(BaseModel):
    content: str = Field(default='',max_length=3000)

class Preview(BaseModel):
    channel: Literal['whatsapp','telegram']
    audience: Literal['all','active','expired','prospect'] = 'all'
    audience_filters: dict = Field(default_factory=dict)


SPAM_WORDS=['gratis','grátis','clique aqui','urgente','ultima chance','última chance','100%','garantido','dinheiro facil','dinheiro fácil','promoção imperdível','imperdivel','imperdível','só hoje','ganhe','sorteio','aproveite já']
def delivery_score(text):
    t=(text or '').strip();low=t.lower();score=100;tips=[]
    if len(t)<20:score-=15;tips.append('Mensagem muito curta: explique a oferta com contexto.')
    if len(t)>900:score-=15;tips.append('Mensagem longa: prefira até 900 caracteres.')
    links=len(re.findall(r'https?://|www\.',low))
    if links>1:score-=15*(links-1);tips.append('Use no máximo 1 link por mensagem.')
    if re.search(r'bit\.ly|tinyurl|encurt|cutt\.ly|is\.gd',low):score-=15;tips.append('Evite encurtadores de link: são associados a spam.')
    letters=[ch for ch in t if ch.isalpha()]
    if letters and sum(ch.isupper() for ch in letters)/len(letters)>0.35:score-=15;tips.append('Muitas letras maiúsculas: soa como grito.')
    if re.search(r'[!?]{3,}',t):score-=10;tips.append('Evite "!!!" ou "???" repetidos.')
    emojis=len(re.findall(r'[\U0001F300-\U0001FAFF\u2600-\u27BF]',t))
    if emojis>6:score-=10;tips.append('Muitos emojis: use até 6.')
    hits=[w for w in SPAM_WORDS if w in low]
    if hits:score-=min(25,8*len(hits));tips.append('Termos de alto risco: '+', '.join(sorted(set(hits)))+'.')
    if '{' not in t:score-=10;tips.append('Personalize com {primeiro_nome} e crie variações como {Oi|Olá|E aí}.')
    elif '|' not in t:score-=5;tips.append('Adicione variações {Oi|Olá} para cada envio ficar único.')
    score=max(0,min(100,score))
    level='excelente' if score>=85 else 'bom' if score>=70 else 'atenção' if score>=50 else 'alto risco'
    return {'score':score,'level':level,'tips':tips or ['Mensagem pronta: clara, personalizada e com baixo risco.']}

def audience_preview(c,channel,audience,filters=None):
    records=c.execute('''SELECT m.status,c.id,c.ever_client,c.expires,
        EXISTS(SELECT 1 FROM identities i WHERE i.customer_id=c.id AND i.channel=m.channel AND NOT EXISTS(SELECT 1 FROM marketing_suppressions s WHERE s.channel=i.channel AND s.peer=i.peer)) AS reachable
        FROM marketing_consents m JOIN customers c ON c.id=m.customer_id WHERE m.channel=?''',(channel,)).fetchall()
    masters=master_customer_ids(c)
    records=[r for r in records if r['id'] not in masters]
    authorized=[r for r in records if r['status']=='opted_in']
    wanted=parse_filters(filters)
    matching=[r for r in authorized if (audience=='all' or customer_status(r)==audience) and matches(c,r,wanted)]
    return {'authorized':len(authorized),'opted_out':sum(r['status']=='opted_out' for r in records),'eligible':sum(bool(r['reachable']) for r in matching),'without_channel':sum(not r['reachable'] for r in matching),'segment':len(matching),'sending_enabled':True}

def clear_suppression(c,customer_id,channel):
    for row in c.execute('SELECT peer FROM identities WHERE customer_id=? AND channel=?',(customer_id,channel)).fetchall():
        peer=row['peer'];raw=peer.split(':',2)[2] if peer.startswith('conn:') else peer
        c.execute('DELETE FROM marketing_suppressions WHERE channel=? AND peer IN (?,?)',(channel,peer,raw))

def handle_optout(c,event):
    text=unicodedata.normalize('NFKD',event.get('text','')).encode('ascii','ignore').decode().strip().lower()
    if text not in {'sair','/sair','parar promocoes','cancelar marketing','cancelar promocoes'}:return False
    channel,peer=event['channel'],event['peer']
    raw_peer=peer.split(':',2)[2] if peer.startswith('conn:') else peer
    c.execute('INSERT OR IGNORE INTO marketing_suppressions VALUES(?,?,?)',(channel,raw_peer,time.time()))
    if not c.execute('INSERT OR IGNORE INTO events(channel,event_id) VALUES(?,?)',(channel,event['event_id'])).rowcount:return True
    # Supressão por identidade, mesmo se o contato ainda não estiver cadastrado.
    c.execute('INSERT OR IGNORE INTO marketing_suppressions VALUES(?,?,?)',(channel,peer,time.time()))
    row=c.execute('SELECT customer_id FROM identities WHERE channel=? AND peer=?',(channel,peer)).fetchone()
    if row:
        c.execute('INSERT INTO marketing_consents VALUES(?,?,"opted_out",?,?) ON CONFLICT(customer_id,channel) DO UPDATE SET status="opted_out",source=excluded.source,updated=excluded.updated',(row['customer_id'],channel,'Descadastro solicitado pelo próprio contato',time.time()))
    audit(c,'cliente','marketing_optout',channel+':'+peer)
    return True

def register(app,require_admin):
    router=APIRouter(prefix='/api/ui/marketing',dependencies=[Depends(require_admin)])

    @router.get('')
    def listing(q:str=Query('',max_length=200),offset:int=Query(0,ge=0)):
        with db() as c:
            items=[]
            for r in c.execute('SELECT * FROM marketing_campaigns ORDER BY updated DESC LIMIT 100'):
                item=dict(r);item['audience_filters']={'tags':parse_filters(item.get('audience_filters'))};items.append(item)
            term='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
            query='SELECT m.*,c.name,c.phone FROM marketing_consents m JOIN customers c ON c.id=m.customer_id WHERE c.name LIKE ? ESCAPE "\\" OR c.phone LIKE ? ESCAPE "\\"'
            total=c.execute('SELECT count(*) FROM ('+query+')',(term,term)).fetchone()[0]
            masters=master_customer_ids(c)
            consents=[dict(r) for r in c.execute(query+' ORDER BY m.updated DESC',(term,term)) if r['customer_id'] not in masters]
            total=len(consents);consents=consents[offset:offset+25]
            return {'campaigns':items,'campaign_total':c.execute('SELECT count(*) FROM marketing_campaigns').fetchone()[0],'drafts':c.execute('SELECT count(*) FROM marketing_campaigns WHERE status="draft"').fetchone()[0],'consents':consents,'consent_total':total,'channels':{x:audience_preview(c,x,'all') for x in ['whatsapp','telegram']},'sending_enabled':True}

    @router.post('/campaigns')
    def create(body:Campaign,s=Depends(require_admin)):
        if not body.title.strip() or not body.content.strip():raise HTTPException(422,'Preencha o título e a mensagem')
        with db() as c:
            row=c.execute('INSERT INTO marketing_campaigns(title,channel,audience,content,created,updated,audience_filters) VALUES(?,?,?,?,?,?,?)',(body.title.strip(),body.channel,body.audience,body.content.strip(),time.time(),time.time(),json.dumps({'tags':parse_filters(body.audience_filters)})))
            audit(c,str(s['admin_id']),'marketing_draft_created',row.lastrowid)
            return {'id':row.lastrowid,'status':'draft'}

    @router.put('/campaigns/{campaign_id}')
    def edit(campaign_id:int,body:Campaign,s=Depends(require_admin)):
        if not body.title.strip() or not body.content.strip():raise HTTPException(422,'Preencha o título e a mensagem')
        with db() as c:
            if not c.execute('SELECT 1 FROM marketing_campaigns WHERE id=? AND status="draft"',(campaign_id,)).fetchone():raise HTTPException(404,'Rascunho não encontrado')
            c.execute('UPDATE marketing_campaigns SET title=?,channel=?,audience=?,content=?,updated=?,audience_filters=? WHERE id=?',(body.title.strip(),body.channel,body.audience,body.content.strip(),time.time(),json.dumps({'tags':parse_filters(body.audience_filters)}),campaign_id))
            audit(c,str(s['admin_id']),'marketing_draft_updated',campaign_id)
        return {'ok':True}

    @router.post('/campaigns/{campaign_id}/archive')
    def archive(campaign_id:int,s=Depends(require_admin)):
        with db() as c:
            if not c.execute('SELECT 1 FROM marketing_campaigns WHERE id=? AND status IN ("draft","completed","cancelled")',(campaign_id,)).fetchone():raise HTTPException(409,'Pause ou cancele a campanha antes de arquivar')
            c.execute('UPDATE marketing_campaigns SET status="archived",updated=? WHERE id=?',(time.time(),campaign_id))
            audit(c,str(s['admin_id']),'marketing_draft_archived',campaign_id)
        return {'ok':True}

    @router.post('/preview')
    def preview(body:Preview):
        with db() as c:return audience_preview(c,body.channel,body.audience,body.audience_filters)

    @router.post('/consents')
    def consent(body:Consent,s=Depends(require_admin)):
        if not body.confirmed:raise HTTPException(422,'Confirme a autorização ou o descadastro antes de registrar')
        if len(body.source.strip())<10:raise HTTPException(422,'Informe a origem e a data da autorização ou do descadastro')
        with db() as c:
            if not c.execute('SELECT 1 FROM customers WHERE id=?',(body.customer_id,)).fetchone():raise HTTPException(404,'Cliente não encontrado')
            c.execute('INSERT INTO marketing_consents VALUES(?,?,?,?,?) ON CONFLICT(customer_id,channel) DO UPDATE SET status=excluded.status,source=excluded.source,updated=excluded.updated',(body.customer_id,body.channel,body.status,body.source.strip(),time.time()))
            if body.status=='opted_in':
                clear_suppression(c,body.customer_id,body.channel)
            audit(c,str(s['admin_id']),'marketing_consent_'+body.status,str(body.customer_id)+':'+body.channel+' | '+body.source.strip())
        return {'ok':True}

    @router.post('/score')
    def score_ep(body:ScoreBody):
        return delivery_score(body.content)

    @router.get('/health')
    def health():
        from .campaign_delivery import warmup_limit
        from datetime import datetime
        from zoneinfo import ZoneInfo
        now=time.time();day=datetime.fromtimestamp(now,ZoneInfo('America/Sao_Paulo')).replace(hour=0,minute=0,second=0,microsecond=0).timestamp();week=now-7*86400
        with db() as c:
            accounts=[]
            for a in c.execute('SELECT * FROM service_accounts WHERE purpose IN ("marketing","both") ORDER BY id').fetchall():
                a=dict(a)
                q=lambda sql,*args:c.execute(sql,args).fetchone()[0]
                sent_today=q("SELECT count(*) FROM marketing_deliveries WHERE account_id=? AND started>=? AND status IN ('sending','sent','failed','uncertain')",a['id'],day)
                sent7=q('SELECT count(*) FROM marketing_deliveries WHERE account_id=? AND sent>=? AND status="sent"',a['id'],week)
                fail7=q('SELECT count(*) FROM marketing_deliveries WHERE account_id=? AND started>=? AND status IN ("failed","uncertain")',a['id'],week)
                outs7=q('SELECT count(*) FROM marketing_suppressions WHERE channel=? AND created>=? AND peer LIKE ?',a['channel'],week,'conn:'+str(a['id'])+':%')
                limit=q('SELECT min(daily_limit) FROM campaign_runs WHERE account_id=? AND status IN ("running","paused")',a['id']) or 0
                warm=warmup_limit(a,now) if a.get('marketing_since') else 20
                rate=round(outs7*100/sent7,1) if sent7 else 0.0
                risk='alto' if rate>=5 or fail7>=5 else 'moderado' if rate>=2 or fail7>=2 else 'baixo'
                accounts.append({'id':a['id'],'name':a['name'],'channel':a['channel'],'marketing':bool(a['marketing']),'status':a['status'] if now-(a['updated'] or 0)<90 else 'offline','sent_today':sent_today,'limit':limit,'warmup_limit':warm,'sent_7d':sent7,'failures_7d':fail7,'optouts_7d':outs7,'optout_rate':rate,'risk':risk})
            running=c.execute('SELECT count(*) FROM marketing_campaigns WHERE status="running"').fetchone()[0]
            optouts=c.execute('SELECT count(*) FROM marketing_suppressions WHERE created>=?',(week,)).fetchone()[0]
            return {'accounts':accounts,'running':running,'optouts_7d':optouts,'sent_today':sum(x['sent_today'] for x in accounts)}
    app.include_router(router)
