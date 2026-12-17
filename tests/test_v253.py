"""v2.5.3 · Assistente IA Shelby: IA primeiro, encaminhamento, avisos no WhatsApp Master, #assumir e provedores."""
import json
import time
import pytest
from app.db import db, init_db, setting
from app.flow import handle
from app.security import encrypt
from app import support_ai
from app.support_ai import assist
from test_master import enable
from test_flow_v226 import PHONE
from test_panel_v2 import admin

CLIENT_PEER='5562933334444@c.us'
CLIENT_PHONE='5562933334444'
BOT_NUMBER='5562900001111'
_n=0

class FakeAI:
    """Substitui httpx.Client: registra a chamada e devolve a resposta programada."""
    calls=[]
    answer='Para assistir, abra o app e reinicie a TV.'
    fail=False
    def __init__(self,**kw):pass
    def __enter__(self):return self
    def __exit__(self,*a):pass
    def post(self,url,headers=None,json=None):
        FakeAI.calls.append({'url':url,'headers':headers,'json':json})
        if FakeAI.fail:raise RuntimeError('offline')
        answer=FakeAI.answer
        class R:
            def raise_for_status(self):pass
            def json(self):return {'choices':[{'message':{'content':answer}}]}
        return R()

@pytest.fixture(autouse=True)
def fake_ai(monkeypatch):
    FakeAI.calls=[];FakeAI.answer='Para assistir, abra o app e reinicie a TV.';FakeAI.fail=False
    monkeypatch.setattr('app.support_ai.httpx.Client',FakeAI)
    yield

def ai_on(c,provider='gemini',**extra):
    values={'support_ai_enabled':'true','support_ai_provider':provider,**extra}
    for k,v in values.items():
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(k,v))
    c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_key",?)',(encrypt('test-key-1234567890'),))

def ev(c,text='',action='',peer=CLIENT_PEER,phone=CLIENT_PHONE):
    global _n;_n+=1
    return handle(c,dict(channel='whatsapp',peer=peer,event_id=f'253:{_n}',verified_phone=phone,name='Carla Lima',text=text,action=action))

def run(result):
    """Executa o job de IA como o BackgroundTasks da API faria."""
    assert result and result.get('support_ai')
    assist(**{k:v for k,v in result.items() if k!='support_ai'})

def texts(c,peer=CLIENT_PEER):
    return [json.loads(r[0])['text'] for r in c.execute('SELECT payload FROM outbox WHERE peer=? AND status!="cancelled" ORDER BY id',(peer,))]

def state(c,peer=CLIENT_PEER):
    return json.loads(c.execute('SELECT state FROM conversations WHERE peer=?',(peer,)).fetchone()[0])

def tickets(c):
    return c.execute('SELECT * FROM tickets ORDER BY id').fetchall()

def seed_plan(c):
    c.execute('UPDATE plans SET price=0,active=0')
    c.execute('UPDATE plans SET price=4500,active=1 WHERE tier="Start" AND devices=1 AND days=30')

def test_support_text_goes_to_ai_with_real_knowledge_and_gemini():
    with db() as c:
        ai_on(c,support_ai_knowledge='Instalação na Samsung: use a loja Samsung Apps.')
        seed_plan(c)
        ev(c,action='home')
        ev(c,action='support:human')
        result=ev(c,'Quanto custa o plano para uma TV?')
        assert result['support_ai'] and state(c)['await']=='ai_pending'
        assert 'Sou o *Shelby*' in texts(c)[-1]  # v2.5.4: apresentação como Shelby
    run(result)
    call=FakeAI.calls[-1]
    assert call['url']=='https://generativelanguage.googleapis.com/v1beta/openai/chat/completions'
    assert call['json']['model']=='gemini-3.5-flash-lite' and 'max_tokens' in call['json'] and 'max_completion_tokens' not in call['json']
    assert call['headers']['Authorization']=='Bearer test-key-1234567890'
    assert call['json']['reasoning_effort']=='medium'
    system=call['json']['messages'][0]['content']
    assert 'R$ 45,00' in system and 'Samsung Apps' in system and 'Carla Lima' in system
    assert call['json']['messages'][-1]=={'role':'user','content':'Quanto custa o plano para uma TV?'}
    with db() as c:
        assert 'reinicie a TV' in texts(c)[-1]
        st=state(c)
        assert st['await']=='support_problem' and st['ai_history'][-1]['role']=='assistant'
        assert not tickets(c)

def test_multi_turn_keeps_history_and_menu_still_works():
    with db() as c:
        ai_on(c)
        ev(c,action='home')
        ev(c,action='support:human')
        r1=ev(c,'Meu app trava quando abro um filme, o que faço?')
    run(r1)
    with db() as c:
        r2=ev(c,'Já reiniciei e continua')
        assert r2 and state(c)['ai_rounds']==2
    run(r2)
    msgs=FakeAI.calls[-1]['json']['messages']
    assert [m['role'] for m in msgs[1:]]==['user','assistant','user']
    with db() as c:
        ev(c,'menu')
        assert 'Como posso ajudar' in texts(c)[-1]

def test_ai_handoff_token_escalates_with_summary_and_notifies_whatsapp_master():
    with db() as c:
        enable(c)
        ai_on(c)
        c.execute('INSERT OR REPLACE INTO settings VALUES("admin_telegram_peer","123456")')
        c.execute('INSERT OR REPLACE INTO connections(channel,status,qr,updated,identity) VALUES("whatsapp","connected","",?,?)',(time.time(),BOT_NUMBER))
        ev(c,action='home')
        ev(c,action='support:human')
        r1=ev(c,'Meu app trava quando abro um filme, o que faço?')
    run(r1)
    FakeAI.answer='ENCAMINHAR_HUMANO'
    with db() as c:
        r2=ev(c,'Preciso trocar meu plano para 2 telas')
    run(r2)
    with db() as c:
        t=tickets(c)[0]
        assert t['status']=='open' and 'O que a IA já tentou' in t['summary'] and 'reinicie a TV' in t['summary']
        assert c.execute('SELECT paused FROM conversations WHERE peer=?',(CLIENT_PEER,)).fetchone()[0]==1
        assert f'#{t["id"]}' in texts(c)[-1] and 'encaminhada' in texts(c)[-1]
        master=texts(c,PHONE+'@c.us')[-1]
        assert f'Atendimento humano #{t["id"]}' in master and f'#resolver {t["id"]}' in master
        assert 'Carla Lima' in master and '+55 (62) 93333-4444' in master and 'WhatsApp' in master and '📝 Resumo:' in master  # v2.5.4: resumo curto e telefone legível
        assert texts(c,BOT_NUMBER+'@c.us')[-1]==master
        assert 'Atendimento humano' in texts(c,'123456')[-1]

def test_notify_connected_number_can_be_disabled_and_dedupes():
    with db() as c:
        enable(c)
        c.execute('INSERT OR REPLACE INTO connections(channel,status,qr,updated,identity) VALUES("whatsapp","connected","",?,?)',(time.time(),PHONE))
        from app.notifications import whatsapp_team_targets
        assert whatsapp_team_targets(c)==[PHONE+'@c.us']
        c.execute('UPDATE connections SET identity=?',(BOT_NUMBER,))
        assert whatsapp_team_targets(c)==[PHONE+'@c.us',BOT_NUMBER+'@c.us']
        c.execute('UPDATE settings SET value="false" WHERE key="notify_connected_number"')
        assert whatsapp_team_targets(c)==[PHONE+'@c.us']
        c.execute('UPDATE connections SET status="offline"')
        c.execute('UPDATE settings SET value="true" WHERE key="notify_connected_number"')
        assert whatsapp_team_targets(c)==[PHONE+'@c.us']

def test_human_request_ai_first_then_insistence_escalates():
    with db() as c:
        ai_on(c)
        ev(c,action='home')
        ev(c,action='support:human')
        r=ev(c,'Quero tirar uma dúvida sobre o aplicativo')
        assert r and r['support_ai'] and not tickets(c)
    run(r)
    with db() as c:
        assert texts(c)[-1].startswith('Para assistir')
        # v2.5.4: só depois de 2 tentativas reais da IA o pedido insistente vai para a equipe.
        ev(c,action='support:human')
        assert not tickets(c) and 'Antes de chamar um especialista' in texts(c)[-1]
        r=ev(c,'Segui o passo e o app continua fechando sozinho')
    run(r)
    with db() as c:
        ev(c,action='support:human')
        t=tickets(c)
        assert len(t)==1 and 'IA' in t[0]['summary']
        assert 'Solicitação #' in texts(c)[-1]

def test_typed_insistence_after_ai_and_max_rounds():
    with db() as c:
        ai_on(c,support_ai_max_rounds='2')
        ev(c,action='home')
        ev(c,action='support:human')
        r=ev(c,'Como instalo o aplicativo na minha TV LG?')
    run(r)
    with db() as c:
        # v2.5.4: insistência sem detalhes após 1 tentativa → resposta educada, sem chamado.
        assert ev(c,'quero falar com um atendente') is None
        assert not tickets(c)
        r=ev(c,'A loja da LG não mostra o aplicativo na busca')
    run(r)
    with db() as c:
        assert ev(c,'quero falar com um atendente') is None
        assert len(tickets(c))==1 and 'insistiu' in tickets(c)[0]['summary']
        c.execute('DELETE FROM tickets');c.execute('UPDATE conversations SET paused=0,state="{}"')
        ev(c,action='home')
        ev(c,action='support:human')
        r1=ev(c,'Como instalo o aplicativo na minha TV LG?')
    run(r1)
    with db() as c:
        r2=ev(c,'Não encontrei a loja')
    run(r2)
    with db() as c:
        assert 'Suporte' in texts(c)[-1]
        assert ev(c,'Continua sem aparecer') is None
        assert 'Limite de rodadas' in tickets(c)[0]['summary']

def test_payment_review_goes_straight_to_human():
    with db() as c:
        ai_on(c)
        ev(c,action='home')
        ev(c,action='support:payment')
        ev(c,action='support:human')
        assert ev(c,'Paguei ontem e não liberou') is None
        assert tickets(c)[0]['category']=='Conferência de pagamento'
    assert FakeAI.calls==[]

def test_ai_failure_and_unsafe_answers_escalate():
    with db() as c:
        ai_on(c)
        ev(c,action='home')
        ev(c,action='support:human')
        r=ev(c,'Minha tela fica preta quando abro o app, ajuda?')
    FakeAI.fail=True
    run(r)
    with db() as c:
        assert len(tickets(c))==1
        c.execute('DELETE FROM tickets');c.execute('UPDATE conversations SET paused=0,state="{}"')
        ev(c,action='home')
        ev(c,action='support:human')
        r=ev(c,'Já paguei o Pix, está tudo certo com meu pagamento?')
    FakeAI.fail=False;FakeAI.answer='Sim, seu pagamento foi confirmado!'
    run(r)
    with db() as c:
        assert len(tickets(c))==1 and not any('foi confirmado' in t for t in texts(c))
    assert support_ai.safe_answer('Me informe sua senha do app')=='ENCAMINHAR_HUMANO'

def test_ai_disabled_keeps_old_behavior():
    with db() as c:
        ev(c,action='home')
        assert ev(c,'Quanto custa o plano para uma TV?') is None
        assert 'Como posso ajudar' in texts(c)[-1]
        ev(c,action='support:human')
        assert ev(c,'Preciso de ajuda') is None
        assert len(tickets(c))==1
    assert FakeAI.calls==[]

def test_greeting_and_short_first_contact_still_show_menu():
    with db() as c:
        ai_on(c)
        assert ev(c,'oi') is None and 'Como posso ajudar' in texts(c)[-1]
        assert ev(c,'teste') is None and 'Como posso ajudar' in texts(c)[-1]

def test_no_ai_while_waiting_and_assumir():
    with db() as c:
        enable(c)
        ai_on(c,support_ai_while_waiting='true')
        ev(c,action='home')
        ev(c,action='support:payment')
        ev(c,action='support:human')
        ev(c,'Paguei e não liberou')
        tid=tickets(c)[0]['id']
        # Mesmo com a opção antiga ligada, a IA não responde durante a espera.
        r=ev(c,'Enquanto espero, como reinicio o app?')
        assert r is None
    with db() as c:
        assert c.execute('SELECT paused FROM conversations WHERE peer=?',(CLIENT_PEER,)).fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM support_messages WHERE ticket_id=? AND direction="ai"',(tid,)).fetchone()[0]==0
        # Menus continuam pausados enquanto o chamado está aberto.
        assert ev(c,action='plans') is None
        ev(c,f'#assumir {tid}',peer=PHONE+'@c.us',phone=PHONE)
        assert 'assumiu' in texts(c,PHONE+'@c.us')[-1]
        assert c.execute('SELECT assumed FROM tickets WHERE id=?',(tid,)).fetchone()[0]==1
        assert ev(c,'Mais uma dúvida, por favor') is None
        assert not any('#assumir' in t for t in texts(c))

def test_while_waiting_stops_after_team_reply_and_when_disabled():
    with db() as c:
        ai_on(c)
        ev(c,action='home')
        ev(c,action='support:payment');ev(c,action='support:human');ev(c,'Paguei e não liberou')
        assert ev(c,'Alguma novidade sobre isso?') is None
        c.execute('UPDATE settings SET value="true" WHERE key="support_ai_while_waiting"')
        tid=tickets(c)[0]['id']
        c.execute('INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,"outgoing","Oi, já vou ver",?)',(tid,time.time()))
        assert ev(c,'Alguma novidade sobre isso?') is None

def test_client_cannot_use_assumir():
    with db() as c:
        enable(c)
        ev(c,action='home')
        ev(c,'#assumir 1')
        assert not any('assumiu' in t for t in texts(c))

def test_providers_openai_and_groq_payloads():
    for prov,url,model,field in [('openai','https://api.openai.com/v1/chat/completions','gpt-4.1-mini','max_completion_tokens'),
                                 ('groq','https://api.groq.com/openai/v1/chat/completions','openai/gpt-oss-120b','max_tokens')]:
        with db() as c:
            c.execute('DELETE FROM conversations');c.execute('DELETE FROM events')
            ai_on(c,provider=prov)
            ev(c,action='home')
            ev(c,action='support:human')
            r=ev(c,'Quais dispositivos vocês atendem?')
        run(r)
        call=FakeAI.calls[-1]
        assert call['url']==url and call['json']['model']==model and field in call['json']

def test_provider_defaults_for_existing_and_new_installs():
    with db() as c:
        assert support_ai.provider(c)=='gemini'
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_key",?)',(encrypt('old-openai-key-123'),))
        assert support_ai.provider(c)=='openai'
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_model","gpt-4.1-mini")')
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_provider","gemini")')
        assert support_ai.model_for(c)=='gemini-3.5-flash-lite'
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_model","gemini-2.0-flash")')
        assert support_ai.model_for(c)=='gemini-3.5-flash-lite'
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_model","gemini-3.8-flash")')
        assert support_ai.model_for(c)=='gemini-3.8-flash'
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_provider","groq")')
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_model","llama-3.3-70b-versatile")')
        assert support_ai.model_for(c)=='openai/gpt-oss-120b'
        # Migração: instalação com chave e sem provedor continua na OpenAI.
        c.execute('DELETE FROM settings WHERE key="support_ai_provider"')
        c.execute('UPDATE settings SET value=? WHERE key="support_ai_instructions"',(support_ai.OLD_DEFAULT_INSTRUCTIONS,))
    init_db()
    with db() as c:
        assert setting(c,'support_ai_provider')=='openai'
        assert 'assistente virtual oficial da Shelby Systems' in setting(c,'support_ai_instructions')
        assert setting(c,'support_ai_max_rounds')=='6' and setting(c,'notify_connected_number')=='true'

def test_settings_validation_and_public_fields():
    with admin() as client:
        ok=client.put('/api/config/settings',json={'support_ai_provider':'groq','support_ai_max_rounds':'8','support_ai_while_waiting':'true','notify_connected_number':'false','support_ai_knowledge':'FAQ '*1500,'support_ai_key':'gsk_test_key_123456'})
        assert ok.status_code==200
        s=client.get('/api/config/settings').json()
        assert s['support_ai_provider']=='groq' and s['support_ai_max_rounds']=='8' and s['support_ai_while_waiting']=='true'
        assert s['notify_connected_number']=='false' and len(s['support_ai_knowledge'])==6000 and s['support_ai_key_configured']
        assert {p['id'] for p in s['support_ai_providers']}=={'gemini','openai','groq'}
        assert 'gsk_test' not in json.dumps(s)
        for bad in [{'support_ai_provider':'claude'},{'support_ai_max_rounds':'0'},{'support_ai_max_rounds':'21'},{'support_ai_max_rounds':'abc'},
                    {'support_ai_while_waiting':'sim'},{'notify_connected_number':'1'},{'support_ai_knowledge':'x'*8001},{'support_ai_model':'modelo com espaço'},{'support_ai_key':'curta'}]:
            assert client.put('/api/config/settings',json=bad).status_code==400,bad

def test_panel_take_silences_ai_and_health_version():
    with db() as c:
        ai_on(c,support_ai_while_waiting='true')
        ev(c,action='home')
        ev(c,action='support:payment');ev(c,action='support:human');ev(c,'Paguei e não liberou')
        tid=tickets(c)[0]['id']
    with admin() as client:
        assert client.post(f'/api/tickets/{tid}/action',json={'action':'take'}).status_code==200
        assert client.get('/health').json()['version']=='2.5.6'
    with db() as c:
        assert c.execute('SELECT assumed FROM tickets WHERE id=?',(tid,)).fetchone()[0]==1
        assert ev(c,'E agora, alguma novidade?') is None
