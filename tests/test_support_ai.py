import json,time
from app.db import db
from app.flow import handle
from app.security import encrypt
from app.support_ai import assist

def test_ai_uses_mock_and_stale_reply_cannot_override_human(monkeypatch):
    class Response:
        def raise_for_status(self): pass
        def json(self): return {'choices':[{'message':{'content':'Verifique a conexão da TV e reinicie o aplicativo.'}}]}
    class Client:
        def __init__(self,**kw): pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,*args,**kw):return Response()
    monkeypatch.setattr('app.support_ai.httpx.Client',Client)
    with db() as c:
        handle(c,{'channel':'whatsapp','peer':'5511999999999@c.us','event_id':'ai-home','verified_phone':'5511999999999','action':'home'})
        state={'await':'ai_pending','ai_job':'job1'}
        c.execute('UPDATE conversations SET state=?',(json.dumps(state),))
        c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_enabled','true')")
        c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_key',?)",(encrypt('mock-key'),))
    assist('whatsapp','5511999999999@c.us','job1','TV está travando')
    with db() as c:
        assert 'Verifique a conexão' in c.execute('SELECT payload FROM outbox ORDER BY id DESC').fetchone()[0]
        count=c.execute('SELECT count(*) FROM outbox').fetchone()[0]
        c.execute('UPDATE conversations SET paused=1,state=?',(json.dumps({'await':'ai_pending','ai_job':'job2'}),))
    assist('whatsapp','5511999999999@c.us','job2','Outra dúvida')
    with db() as c:
        assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==count
