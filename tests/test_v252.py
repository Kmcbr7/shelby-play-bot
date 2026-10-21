"""v2.5.2 · Comando #resolver da equipe e mensagem de encerramento."""
import json
import time
from app.db import db
from app.flow import handle
from app.notifications import handoff
from test_master import enable
from test_flow_v226 import PHONE
from test_panel_v2 import admin

CLIENT_PEER='5562911112222@c.us'
CLIENT_PHONE='5562911112222'
_n=0

def ev(c,peer,phone,text):
    global _n;_n+=1
    return handle(c,dict(channel='whatsapp',peer=peer,event_id=f'252:{_n}',verified_phone=phone,name='Joana Souza',text=text))

def last(c,peer):
    row=c.execute('SELECT payload FROM outbox WHERE channel="whatsapp" AND peer=? ORDER BY id DESC',(peer,)).fetchone()
    return json.loads(row[0])['text'] if row else ''

def open_ticket(c):
    ev(c,CLIENT_PEER,CLIENT_PHONE,'oi')
    customer=c.execute('SELECT * FROM customers WHERE phone=?',(CLIENT_PHONE,)).fetchone()
    return handoff(c,'whatsapp',CLIENT_PEER,customer,'Atendimento','Cliente pediu ajuda')

def test_master_resolves_without_client_seeing_command():
    with db() as c:
        enable(c)
        tid=open_ticket(c)
        before=c.execute('SELECT count(*) FROM outbox WHERE peer=?',(CLIENT_PEER,)).fetchone()[0]
        ev(c,PHONE+'@c.us',PHONE,f'#resolver {tid}')
        assert 'resolvido' in last(c,PHONE+'@c.us')
        assert c.execute('SELECT status FROM tickets WHERE id=?',(tid,)).fetchone()[0]=='closed'
        assert c.execute('SELECT paused FROM conversations WHERE peer=?',(CLIENT_PEER,)).fetchone()[0]==0
        msgs=[json.loads(r[0])['text'] for r in c.execute('SELECT payload FROM outbox WHERE peer=? AND id>(SELECT coalesce(max(id),0)-5 FROM outbox)',(CLIENT_PEER,))]
        assert c.execute('SELECT count(*) FROM outbox WHERE peer=?',(CLIENT_PEER,)).fetchone()[0]==before+1
        assert 'Atendimento finalizado' in last(c,CLIENT_PEER) and 'Joana' in last(c,CLIENT_PEER)
        assert not any('#resolver' in m for m in msgs)

def test_silent_resolve_and_open_list():
    with db() as c:
        enable(c)
        tid=open_ticket(c)
        ev(c,PHONE+'@c.us',PHONE,'#abertos')
        assert f'#{tid}' in last(c,PHONE+'@c.us')
        before=c.execute('SELECT count(*) FROM outbox WHERE peer=?',(CLIENT_PEER,)).fetchone()[0]
        ev(c,PHONE+'@c.us',PHONE,f'#resolver {tid} sem aviso')
        assert c.execute('SELECT count(*) FROM outbox WHERE peer=?',(CLIENT_PEER,)).fetchone()[0]==before

def test_client_cannot_use_command():
    with db() as c:
        enable(c)
        tid=open_ticket(c)
        c.execute('UPDATE conversations SET paused=0 WHERE peer=?',(CLIENT_PEER,))
        ev(c,CLIENT_PEER,CLIENT_PHONE,f'#resolver {tid}')
        assert c.execute('SELECT status FROM tickets WHERE id=?',(tid,)).fetchone()[0]=='open'

def test_custom_message_and_panel_close():
    with db() as c:
        enable(c)
        tid=open_ticket(c)
        c.execute("INSERT OR REPLACE INTO settings VALUES('ticket_resolved_message','Tudo certo, {nome}! Chamado {atendimento} concluído.')")
    with admin() as client:
        assert client.post(f'/api/tickets/{tid}/action',json={'action':'close'}).status_code==200
    with db() as c:
        assert last(c,CLIENT_PEER)==f'Tudo certo, Joana! Chamado #{tid} concluído.'
        assert c.execute('SELECT status FROM tickets WHERE id=?',(tid,)).fetchone()[0]=='closed'
