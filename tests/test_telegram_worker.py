from workers.telegram import bot

class Stop(BaseException):
    pass

class Response:
    def __init__(self,data): self.data=data
    def raise_for_status(self): pass
    def json(self): return self.data


def test_telegram_panel_token_connect_and_persistent_disconnect(monkeypatch,tmp_path):
    reports=[];checks=[];cycle=0
    token='123456789:'+('A'*35)
    class Client:
        def __init__(self,**kw): pass
        def get(self,url,**kw):
            nonlocal cycle
            if url.endswith('/internal/channels/telegram'):
                cycle+=1
                return Response({'enabled':cycle==1,'token':token})
            if url.endswith('/internal/commands/telegram'):
                return Response([{'id':1,'action':'connect'}] if cycle==1 else [{'id':2,'action':'disconnect'}])
            if url.endswith('/internal/outbox/telegram'): return Response([])
            raise AssertionError(url)
        def post(self,url,json,**kw):
            if url.endswith('/internal/connection'):
                reports.append(json);return Response({'ok':True})
            if '/internal/commands/' in url:
                checks.append(json);return Response({'ok':True})
            assert url.startswith('https://api.telegram.org/bot'+token+'/')
            method=url.rsplit('/',1)[-1]
            result={'getMe':{'id':123456789,'username':'shelby_qa_bot'},'getWebhookInfo':{'url':''},'setMyCommands':True,'getUpdates':[]}[method]
            return Response({'ok':True,'result':result})
    monkeypatch.setattr(bot.httpx,'Client',Client)
    monkeypatch.setattr(bot,'TOKEN','')
    monkeypatch.setenv('WORKER_DATA',str(tmp_path))
    monkeypatch.setattr(bot.time,'sleep',lambda _:(_ for _ in ()).throw(Stop()))
    try: bot.main()
    except Stop: pass
    assert reports[0]['status']=='connected'
    assert reports[0]['identity']=='@shelby_qa_bot'
    assert reports[-1]['status']=='stopped'
    assert all(c['success'] for c in checks)
    assert (tmp_path/'bot-id.txt').read_text()=='123456789'


def test_telegram_without_token_stays_available_to_configuration(monkeypatch,tmp_path):
    reports=[]
    class Client:
        def __init__(self,**kw): pass
        def get(self,url,**kw):
            return Response({'enabled':True,'token':''} if '/channels/' in url else [])
        def post(self,url,json,**kw):
            assert url.endswith('/internal/connection')
            reports.append(json);return Response({'ok':True})
    monkeypatch.setattr(bot.httpx,'Client',Client)
    monkeypatch.setattr(bot,'TOKEN','')
    monkeypatch.setenv('WORKER_DATA',str(tmp_path))
    monkeypatch.setattr(bot.time,'sleep',lambda _:(_ for _ in ()).throw(Stop()))
    try: bot.main()
    except Stop: pass
    assert reports[-1]['status']=='unconfigured'
