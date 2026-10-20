"""Marketing isolado: consentimentos, rascunhos e simulação, sem disparos."""
import time
import unicodedata
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from .db import db, audit
from .panel_api import customer_status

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

class Consent(BaseModel):
    customer_id: int = Field(gt=0)
    channel: Literal['whatsapp','telegram']
    status: Literal['opted_in','opted_out']
    source: str = Field(min_length=10,max_length=500)
    confirmed: bool = False

class Preview(BaseModel):
    channel: Literal['whatsapp','telegram']
    audience: Literal['all','active','expired','prospect'] = 'all'

def audience_preview(c,channel,audience):
    records=c.execute('''SELECT m.status,c.id,c.ever_client,c.expires,
        EXISTS(SELECT 1 FROM identities i WHERE i.customer_id=c.id AND i.channel=m.channel AND NOT EXISTS(SELECT 1 FROM marketing_suppressions s WHERE s.channel=i.channel AND s.peer=i.peer)) AS reachable
        FROM marketing_consents m JOIN customers c ON c.id=m.customer_id WHERE m.channel=?''',(channel,)).fetchall()
    authorized=[r for r in records if r['status']=='opted_in']
    matching=[r for r in authorized if audience=='all' or customer_status(r)==audience]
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
            items=[dict(r) for r in c.execute('SELECT * FROM marketing_campaigns ORDER BY updated DESC LIMIT 100')]
            term='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
            query='SELECT m.*,c.name,c.phone FROM marketing_consents m JOIN customers c ON c.id=m.customer_id WHERE c.name LIKE ? ESCAPE "\\" OR c.phone LIKE ? ESCAPE "\\"'
            total=c.execute('SELECT count(*) FROM ('+query+')',(term,term)).fetchone()[0]
            consents=[dict(r) for r in c.execute(query+' ORDER BY m.updated DESC LIMIT 25 OFFSET ?',(term,term,offset))]
            return {'campaigns':items,'campaign_total':c.execute('SELECT count(*) FROM marketing_campaigns').fetchone()[0],'drafts':c.execute('SELECT count(*) FROM marketing_campaigns WHERE status="draft"').fetchone()[0],'consents':consents,'consent_total':total,'channels':{x:audience_preview(c,x,'all') for x in ['whatsapp','telegram']},'sending_enabled':True}

    @router.post('/campaigns')
    def create(body:Campaign,s=Depends(require_admin)):
        if not body.title.strip() or not body.content.strip():raise HTTPException(422,'Preencha o título e a mensagem')
        with db() as c:
            row=c.execute('INSERT INTO marketing_campaigns(title,channel,audience,content,created,updated) VALUES(?,?,?,?,?,?)',(body.title.strip(),body.channel,body.audience,body.content.strip(),time.time(),time.time()))
            audit(c,str(s['admin_id']),'marketing_draft_created',row.lastrowid)
            return {'id':row.lastrowid,'status':'draft'}

    @router.put('/campaigns/{campaign_id}')
    def edit(campaign_id:int,body:Campaign,s=Depends(require_admin)):
        if not body.title.strip() or not body.content.strip():raise HTTPException(422,'Preencha o título e a mensagem')
        with db() as c:
            if not c.execute('SELECT 1 FROM marketing_campaigns WHERE id=? AND status="draft"',(campaign_id,)).fetchone():raise HTTPException(404,'Rascunho não encontrado')
            c.execute('UPDATE marketing_campaigns SET title=?,channel=?,audience=?,content=?,updated=? WHERE id=?',(body.title.strip(),body.channel,body.audience,body.content.strip(),time.time(),campaign_id))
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
        with db() as c:return audience_preview(c,body.channel,body.audience)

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
    app.include_router(router)
