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


def test_clean_navigation_classification():
    assert bot.is_navigation({'text':'💼 Serviços\nEscolha:','options':[['tv_services','📺 Serviços TV']]})
    assert bot.is_navigation({'text':'🎁 Escolha seu teste','options':[['test:x','TESTE COMPLETO']]})
    # Importantes nunca são editadas/apagadas, mesmo com botões.
    assert not bot.is_navigation({'text':'💳 Pagamento via Pix · Pedido #7','options':[['proof','📎 Enviar comprovante']]})
    assert not bot.is_navigation({'text':'🔑 Seus dados de acesso','options':[['home','Menu principal']]})
    assert not bot.is_navigation({'text':'✅ Solicitação #3 registrada.','options':[['home','Menu principal']]})
    assert not bot.is_navigation({'text':'Compartilhe seu contato','options':[['home','Menu']],'request_contact':True})
    assert not bot.is_navigation({'text':'Resposta do suporte','options':[]})


def test_clean_navigation_edits_previous_screen_and_preserves_pix(monkeypatch,tmp_path):
    token='123456789:'+('A'*35)
    calls=[];acks=[];cycle=0;next_id=100
    rows=[
        [{'id':1,'peer':'55','payload':{'text':'Menu principal','options':[['services','💼 Serviços']]}}],
        [{'id':2,'peer':'55','payload':{'text':'💼 Serviços','options':[['tv_services','📺 Serviços TV'],['home','Menu principal']]}}],
        [{'id':3,'peer':'55','payload':{'text':'💳 Pagamento via Pix · Pedido #7\nChave Pix: exemplo','options':[['proof','📎 Enviar comprovante']]}}],
        [{'id':4,'peer':'55','payload':{'text':'Menu principal','options':[['services','💼 Serviços']]}}],
    ]
    class Client:
        def __init__(self,**kw): pass
        def get(self,url,**kw):
            nonlocal cycle
            if url.endswith('/internal/channels/telegram'):
                cycle+=1
                if cycle>len(rows): raise Stop()
                return Response({'enabled':True,'token':token})
            if url.endswith('/internal/commands/telegram'): return Response([])
            if url.endswith('/internal/outbox/telegram'): return Response(rows[cycle-1])
            raise AssertionError(url)
        def post(self,url,json=None,**kw):
            nonlocal next_id
            if '/internal/outbox/' in url and url.endswith('/ack'):
                acks.append(json);return Response({'ok':True})
            if url.endswith('/internal/connection'): return Response({'ok':True})
            method=url.rsplit('/',1)[-1]
            calls.append((method,json))
            if method=='getMe': result={'id':123456789,'username':'shelby_qa_bot'}
            elif method=='getWebhookInfo': result={'url':''}
            elif method=='getUpdates': result=[]
            elif method=='sendMessage':
                next_id+=1;result={'message_id':next_id}
            else: result=True
            return Response({'ok':True,'result':result})
    monkeypatch.setattr(bot.httpx,'Client',Client)
    monkeypatch.setattr(bot,'TOKEN','')
    monkeypatch.setenv('WORKER_DATA',str(tmp_path))
    try: bot.main()
    except Stop: pass
    methods=[m for m,_ in calls]
    # 1ª tela envia, 2ª edita a mesma mensagem, Pix envia novo e apaga só o
    # menu antigo, tela seguinte envia nova (Pix nunca editado/apagado).
    assert methods.count('sendMessage')==3
    edits=[b for m,b in calls if m=='editMessageText']
    assert len(edits)==1 and edits[0]['message_id']==101 and 'Serviços TV' in str(edits[0]['reply_markup'])
    deletes=[b for m,b in calls if m=='deleteMessage']
    assert [d['message_id'] for d in deletes]==[101]
    assert all(a['success'] for a in acks)
