"""v2.5.4 · Horário configurável, recado fora do horário, pedido de atendente educado, IA para dúvidas gerais,
menu novo, Área do Cliente no chat, teste só com apps gratuitos, comandos Master e higiene de mídia."""
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from fastapi.testclient import TestClient
from app.db import db, init_db, setting
from app.flow import handle, HOME
from app.security import encrypt
from app import hours, support_ai, textsafe
from app.notifications import flush_pending
from app.main import app
from test_v253 import FakeAI, fake_ai, ai_on, run, seed_plan  # noqa: F401 (fixture autouse)
from test_master import enable
from test_flow_v226 import PHONE as MASTER_PHONE
from test_panel_v2 import admin

TZ = ZoneInfo('America/Sao_Paulo')
PEER = '5562944445555@c.us'
CPHONE = '5562944445555'
MASTER_PEER = MASTER_PHONE + '@c.us'
_n = 0


def ev(c, text='', action='', peer=PEER, phone=CPHONE, media='', name='Daniela Souza'):
    global _n
    _n += 1
    return handle(c, dict(channel='whatsapp', peer=peer, event_id=f'254:{_n}', verified_phone=phone, name=name, text=text, action=action, media=media))


def master(c, text):
    ev(c, text, peer=MASTER_PEER, phone=MASTER_PHONE, name='Dono')
    return texts(c, MASTER_PEER)[-1]


def texts(c, peer=PEER):
    return [json.loads(r[0])['text'] for r in c.execute('SELECT payload FROM outbox WHERE peer=? AND status!="cancelled" ORDER BY id', (peer.split(':')[-1] if peer.startswith('conn:') else peer,))]


def last(c, peer=PEER):
    row = c.execute('SELECT payload FROM outbox WHERE peer=? AND status!="cancelled" ORDER BY id DESC LIMIT 1', (peer,)).fetchone()
    return json.loads(row[0])


def tickets(c):
    return c.execute('SELECT * FROM tickets ORDER BY id').fetchall()


def state(c, peer=PEER):
    return json.loads(c.execute('SELECT state FROM conversations WHERE peer=?', (peer,)).fetchone()[0])


def at(monkeypatch, *args):
    monkeypatch.setattr('app.hours.now_sp', lambda: datetime(*args, tzinfo=TZ))


def client_customer(c, phone=CPHONE, name='Daniela Souza', expires='31/12/2099', access='Usuário: dani\nSenha: 123abc', plan='Premium'):
    c.execute('INSERT INTO customers(phone,contact_phone,name,ever_client,plan,expires,access,devices) VALUES(?,?,?,?,?,?,?,2)',
              (phone, phone, name, 1, plan, expires, encrypt(access) if access else ''))
    return c.execute('SELECT id FROM customers WHERE phone=?', (phone,)).fetchone()[0]


# ------------------------------------------------------------------ B · horário configurável

def test_default_hours_and_labels():
    with db() as c:
        assert hours.summary(c) == 'Seg a Sex: 09h às 18h · Sábado: 09h às 15h · Domingo: fechado'
        wed10 = datetime(2026, 10, 21, 10, tzinfo=TZ)
        wed19 = datetime(2026, 10, 21, 19, tzinfo=TZ)
        sat16 = datetime(2026, 10, 24, 16, tzinfo=TZ)
        sun10 = datetime(2026, 10, 25, 10, tzinfo=TZ)
        mon8 = datetime(2026, 10, 26, 8, tzinfo=TZ)
        assert hours.is_open(c, wed10) and not hours.is_open(c, wed19) and not hours.is_open(c, sun10)
        assert 'atende agora' in hours.status_message(c, wed10) and 'até as 18h' in hours.status_message(c, wed10)
        assert hours.return_label(c, wed19) == 'amanhã (quinta-feira) às 09h'
        assert hours.return_label(c, sat16) == 'segunda-feira às 09h'
        assert hours.return_label(c, sun10) == 'amanhã (segunda-feira) às 09h'
        assert hours.return_label(c, mon8) == 'hoje às 09h'
        assert 'Retornamos segunda-feira às 09h' in hours.status_message(c, sat16)


def test_hours_validation_and_custom_schedule():
    with pytest.raises(ValueError):
        hours.validate('{"seg":{"open":true,"start":"18:00","end":"09:00"}}')
    with pytest.raises(ValueError):
        hours.validate('{"seg":{"open":true,"start":"9h","end":"18:00"}}')
    with pytest.raises(ValueError):
        hours.validate('isso não é json')
    custom = {d: {'open': False} for d in hours.DAYS}
    custom['dom'] = {'open': True, 'start': '10:00', 'end': '12:30'}
    with db() as c:
        c.execute('UPDATE settings SET value=? WHERE key="support_hours_json"', (hours.validate(json.dumps(custom)),))
        assert hours.summary(c).endswith('Domingo: 10h às 12h30')
        assert hours.return_label(c, datetime(2026, 10, 21, 10, tzinfo=TZ)) == 'domingo às 10h'
        # JSON corrompido no banco volta ao padrão em vez de quebrar o bot.
        c.execute('UPDATE settings SET value="{" WHERE key="support_hours_json"')
        assert hours.schedule(c)['sab']['end'] == '15:00'


def test_settings_api_hours_and_min_attempts():
    good = {d: {'open': d != 'dom', 'start': '08:00', 'end': '17:00'} for d in hours.DAYS}
    with admin() as client:
        assert client.put('/api/config/settings', json={'support_hours_json': json.dumps(good), 'support_ai_min_attempts': '3'}).status_code == 200
        s = client.get('/api/config/settings').json()
        assert json.loads(s['support_hours_json'])['seg'] == {'open': True, 'start': '08:00', 'end': '17:00'}
        assert json.loads(s['support_hours_json'])['dom']['open'] is False and s['support_ai_min_attempts'] == '3'
        for bad in [{'support_ai_min_attempts': '0'}, {'support_ai_min_attempts': '11'}, {'support_ai_min_attempts': 'x'},
                    {'support_hours_json': '{"seg":{"open":true,"start":"10:00","end":"09:00"}}'}, {'support_hours_json': '[]'}]:
            r = client.put('/api/config/settings', json=bad)
            assert r.status_code == 400, bad
        assert client.get('/health').json()['version'] == '2.5.6'
        html = client.get('/').text
        assert 'panel.js?v=2.5.8' in html
    with db() as c:
        assert 'Seg a Sex: 08h às 17h' in hours.summary(c)


def test_ai_knowledge_has_hours_general_info_and_client_area():
    with db() as c:
        seed_plan(c)
        k = support_ai.knowledge(c, None, 'whatsapp')
        assert 'HORÁRIO DA EQUIPE HUMANA' in k and 'Sábado: 09h às 15h' in k and 'ONLINE' in k
        assert 'Área do Cliente' in k and 'SOBRE A SHELBY SYSTEMS' in k and 'R$ 45,00' in k and 'RENOVAÇÃO' in k and 'PAGAMENTO' in k
        prompt = support_ai.system_prompt(c, None, 'whatsapp')
        assert 'tente resolver' in prompt and 'HORÁRIO DA EQUIPE HUMANA' in prompt


def test_ai_knowledge_offline_says_when_specialist_returns(monkeypatch):
    at(monkeypatch, 2026, 10, 24, 20, 0)
    with db() as c:
        k = support_ai.knowledge(c, None, 'whatsapp')
        assert 'OFFLINE' in k and 'segunda-feira às 09h' in k


# ------------------------------------------------------------------ A · bugs de produção

def test_newsletter_broadcast_and_groups_never_open_tickets():
    with db() as c:
        ai_on(c)
        for peer in ['120363337605066160@newsletter', 'status@broadcast', '123456@broadcast', '5562@g.us', 'conn:3:99@newsletter']:
            assert ev(c, 'quero falar com um atendente agora por favor', peer=peer, phone=None) is None
            assert ev(c, action='support:human', peer=peer, phone=None) is None
        assert not tickets(c) and c.execute('SELECT count(*) FROM outbox').fetchone()[0] == 0
        assert c.execute('SELECT count(*) FROM customers').fetchone()[0] == 0
    worker = {'Authorization': 'Bearer test-worker-token-with-more-than-32-characters'}
    with TestClient(app) as client:
        r = client.post('/internal/events', headers=worker, json={'channel': 'whatsapp', 'peer': '120363337605066160@newsletter', 'event_id': 'nl1', 'text': 'Promoção'})
        assert r.json().get('ignored') is True


def test_base64_media_never_reaches_ticket_notice_or_ai():
    blob = '/9j/' + 'QUJD' * 2000
    worker = {'Authorization': 'Bearer test-worker-token-with-more-than-32-characters'}
    with db() as c:
        enable(c)
        c.execute('INSERT OR REPLACE INTO settings VALUES("admin_telegram_peer","123456")')
    with TestClient(app) as client:
        base = {'channel': 'whatsapp', 'peer': PEER, 'verified_phone': CPHONE, 'name': 'Daniela Souza'}
        client.post('/internal/events', headers=worker, json={**base, 'event_id': 'b1', 'action': 'support:human'})
        # Worker antigo mandando o base64 como texto: vira mídia, nunca descrição.
        client.post('/internal/events', headers=worker, json={**base, 'event_id': 'b2', 'text': blob[:4000]})
        with db() as c:
            assert not tickets(c) and 'por texto' in texts(c)[-1]
        client.post('/internal/events', headers=worker, json={**base, 'event_id': 'b3', 'text': 'Meu app não abre na TV'})
        client.post('/internal/events', headers=worker, json={**base, 'event_id': 'b4', 'text': blob[:4000]})
    with db() as c:
        t = tickets(c)[0]
        assert '/9j/' not in json.dumps([dict(r) for r in c.execute('SELECT text FROM support_messages')])
        assert '/9j/' not in t['summary'] and '[imagem]' in t['summary']
        notices = texts(c, MASTER_PEER) + texts(c, '123456')
        assert notices and all('/9j/' not in n and len(n) < 3800 for n in notices)
    assert textsafe.clean('iVBORw0KGgo' + 'A' * 400) == '[imagem]'
    assert textsafe.clean('T2dnUwACAAAA' + 'B' * 400) == '[áudio]'
    assert textsafe.clean('JVBERi0xLjQ' + 'C' * 400) == '[arquivo]'
    assert textsafe.clean('Olá, minha TV é LG') == 'Olá, minha TV é LG'
    state = {}
    support_ai.remember(state, 'user', blob)
    assert state['ai_history'][0]['content'] == '[imagem]'


def test_notice_format_is_short_and_readable():
    with db() as c:
        enable(c)
        ai_on(c)
        ev(c, action='home')
        ev(c, action='support:human')
        r = ev(c, 'Meu aplicativo fecha sozinho quando abro os canais de esporte, o que faço?')
    run(r)
    FakeAI.answer = 'ENCAMINHAR_HUMANO'
    with db() as c:
        r = ev(c, 'Já fiz isso e continua fechando, preciso que vejam minha conta')
    run(r)
    with db() as c:
        t = tickets(c)[0]
        notice = texts(c, MASTER_PEER)[-1]
        for piece in ['🔔', f'Atendimento humano #{t["id"]}', '👤 Cliente: Daniela Souza · +55 (62) 94444-5555', '📡 Canal: WhatsApp', '📌 Motivo:', '📝 Resumo: O cliente pediu ajuda com', f'#assumir {t["id"]}', f'#resolver {t["id"]}']:
            assert piece in notice, piece
        assert 'Última mensagem' not in notice and 'Fora do horário' not in notice
        resumo = [l for l in notice.splitlines() if l.startswith('📝')][0]
        assert len(resumo) < 460


# ------------------------------------------------------------------ C · pedido de atendente

def test_human_button_greets_and_insistence_without_details_does_not_escalate():
    with db() as c:
        ai_on(c)
        ev(c, action='home')
        ev(c, action='support:human')
        intro = texts(c)[-1]
        assert 'Daniela' in intro and '*Shelby*' in intro and 'assistente virtual' in intro and 'especialista' in intro and 'Me conte' in intro
        for msg in ['quero falar com um atendente', 'atendente agora!!', 'quero humano por favor']:
            assert ev(c, msg) is None
        ev(c, action='support:human')
        assert not tickets(c) and FakeAI.calls == []
        assert all('rude' not in t for t in texts(c))
        assert 'especialista' in texts(c)[-1] or 'ajudar' in texts(c)[-1]
        r = ev(c, 'Minha TV Samsung mostra erro de conexão ao abrir o app')
        assert r and r['support_ai']
    run(r)
    with db() as c:
        assert state(c)['ai_attempts'] == 1
        assert ev(c, 'quero atendente') is None and not tickets(c)


def test_typed_human_request_outside_support_gets_menu_not_ai():
    with db() as c:
        ai_on(c)
        # Pedido digitado fora do Suporte não chama a IA: menu principal.
        assert ev(c, 'quero humano') is None
        assert 'Como posso ajudar' in texts(c)[-1] and FakeAI.calls == []


def test_ai_judged_handoff_escalates_immediately_and_min_attempts_configurable():
    with db() as c:
        ai_on(c)
        ev(c, action='support:human')
        r = ev(c, 'Preciso trocar meu plano para 4 telas hoje')
    FakeAI.answer = 'ENCAMINHAR_HUMANO'
    run(r)
    with db() as c:
        assert len(tickets(c)) == 1 and 'encaminhada' in texts(c)[-1]
        c.execute('DELETE FROM tickets');c.execute('UPDATE conversations SET paused=0,state="{}"')
        c.execute('UPDATE settings SET value="1" WHERE key="support_ai_min_attempts"')
        ev(c, action='support:human')
        r = ev(c, 'O canal de filmes não carrega na minha TV Box')
    FakeAI.answer = 'Reinicie o aparelho e teste novamente.'
    run(r)
    with db() as c:
        ev(c, action='support:human')
        assert len(tickets(c)) == 1


def test_default_instructions_migration_replaces_only_unedited():
    with db() as c:
        c.execute('UPDATE settings SET value=? WHERE key="support_ai_instructions"', (support_ai.V253_DEFAULT_INSTRUCTIONS,))
    init_db()
    with db() as c:
        assert setting(c, 'support_ai_instructions') == support_ai.DEFAULT_INSTRUCTIONS
        assert 'Só responda ENCAMINHAR_HUMANO' in support_ai.DEFAULT_INSTRUCTIONS
        c.execute('UPDATE settings SET value="Minhas regras" WHERE key="support_ai_instructions"')
    init_db()
    with db() as c:
        assert setting(c, 'support_ai_instructions') == 'Minhas regras'
        assert setting(c, 'support_ai_min_attempts') == '2' and json.loads(setting(c, 'support_hours_json'))['dom']['open'] is False


# ------------------------------------------------------------------ IA para dúvidas gerais

def test_general_questions_go_to_ai_only_via_support_with_menu_suggestions():
    with db() as c:
        ai_on(c)
        seed_plan(c)
        c.execute('UPDATE settings SET value="true" WHERE key="trials_enabled"')
        assert ev(c, 'quanto custa o plano mensal') is None  # texto livre: menu, sem IA
        ev(c, action='support:human')
        r = ev(c, 'quanto custa o plano mensal')
        assert r and r['support_ai']
    FakeAI.answer = 'O plano Start para 1 tela custa R$ 45,00 por 30 dias. Você também pode fazer um teste grátis antes de contratar.'
    run(r)
    with db() as c:
        opts = [o[0] for o in last(c)['options']]
        assert 'plans' in opts and opts[-3:] == ['ai_ok', 'support:human', 'home']
        assert len(opts) <= 5


def test_client_suggestion_points_to_client_area_and_greetings_stay_menu():
    with db() as c:
        ai_on(c)
        client_customer(c)
        ev(c, action='support:human')
        r = ev(c, 'Até quando vai a validade do meu plano?')
    FakeAI.answer = 'Seu plano vence em 31/12/2099. Você pode conferir na Área do Cliente.'
    run(r)
    with db() as c:
        opts = [o[0] for o in last(c)['options']]
        assert 'ca_plan' in opts and 'trial_start' not in opts
        c.execute('DELETE FROM conversations')
        for greeting in ['boa noite pessoal', 'oi', 'Olá, tudo bem']:
            assert ev(c, greeting) is None and 'Como posso ajudar' in texts(c)[-1]


# ------------------------------------------------------------------ D · menu principal

def test_main_menu_order_pitch_and_about_still_works():
    assert [a for a, _ in HOME] == ['products', 'services', 'client_area', 'support']
    assert dict(HOME)['products'] == '🛍️ Produtos'
    assert dict(HOME)['services'] == '💼 Serviços'
    with db() as c:
        enable(c)
        ev(c, action='home')
        msg = last(c)
        assert [o[0] for o in msg['options']] == [a for a, _ in HOME] and '📺' in msg['text'].splitlines()[2]
        assert not any(o[0] == 'about' for o in msg['options'])
        ev(c, action='about')
        assert 'Conheça a Shelby Systems' in texts(c)[-1] and 'Sábado: 09h às 15h' in texts(c)[-1]
        ev(c, action='home', peer=MASTER_PEER, phone=MASTER_PHONE)
        assert last(c, MASTER_PEER)['options'][-1][0] == 'master_home'
        c.execute('INSERT INTO apps(name,price,validity,brands,instructions,active,license_type) VALUES("IBO Pro",3000,"1 ano","LG","",1,"paid")')
        ev(c, action='apps')
        assert texts(c)[-1].startswith('📲 Apps premium') and 'IBO Pro' in json.dumps(last(c)['options'], ensure_ascii=False)


# ------------------------------------------------------------------ E · Área do Cliente

def test_client_area_for_non_client():
    with db() as c:
        ev(c, action='client_area')
        msg = last(c)
        assert 'Você ainda não tem plano ativo' in msg['text']
        ids = [o[0] for o in msg['options']]
        assert 'plans' in ids and 'trial_start' in ids


def test_client_area_plan_access_and_payments():
    with db() as c:
        cid = client_customer(c)
        c.execute('INSERT INTO orders(customer_id,channel,peer,amount,status,created) VALUES(?,?,?,?,?,?)', (cid, 'whatsapp', PEER, 4500, 'fulfilled', time.time()))
        c.execute('INSERT INTO orders(customer_id,channel,peer,amount,status,created) VALUES(?,?,?,?,?,?)', (cid, 'whatsapp', PEER, 4500, 'review', time.time()))
        ev(c, action='client_area')
        assert [o[0] for o in last(c)['options']] == ['ca_plan', 'ca_access', 'renew', 'ca_payments', 'support', 'home']
        ev(c, action='ca_plan')
        assert 'Premium' in texts(c)[-1] and '31/12/2099' in texts(c)[-1] and 'Ativo' in texts(c)[-1] and 'Faltam' in texts(c)[-1]
        ev(c, action='ca_access')
        assert 'Usuário: dani' in texts(c)[-1] and 'Senha: 123abc' in texts(c)[-1]
        assert c.execute('SELECT count(*) FROM audit WHERE action="client_access_resent"').fetchone()[0] == 1
        ev(c, action='ca_payments')
        assert 'R$ 45,00' in texts(c)[-1] and 'Entregue' in texts(c)[-1] and 'Em conferência' in texts(c)[-1]
        ev(c, action='renew')
        assert 'Renovar meu plano' in json.dumps(last(c)['options'], ensure_ascii=False)


def test_client_area_without_saved_access_or_expired():
    with db() as c:
        client_customer(c, access='')
        ev(c, action='ca_access')
        assert 'Não encontrei dados de acesso' in texts(c)[-1] and 'support' in [o[0] for o in last(c)['options']]
        c.execute('UPDATE customers SET expires="01/01/2020",access=?', (encrypt('Usuário: x'),))
        ev(c, action='ca_access')
        assert 'vencido' in texts(c)[-1] and 'Usuário: x' not in texts(c)[-1]


# ------------------------------------------------------------------ F · teste só com apps gratuitos

def test_trial_lists_only_free_apps_and_no_license_price():
    with db() as c:
        c.execute('UPDATE settings SET value="true" WHERE key="trials_enabled"')
        c.execute('INSERT INTO apps(name,price,validity,brands,instructions,active,license_type) VALUES("App Pago",5000,"1 ano","","Instruções pago",1,"paid")')
        c.execute('INSERT INTO apps(name,price,validity,brands,instructions,active,license_type) VALUES("App Livre",0,"","","Instruções livre",1,"free")')
        state_ = {'trial_started': True, 'trial_device': 'mobile', 'platform': 'Android', 'purpose': 'trial'}
        ev(c, action='home')
        c.execute('UPDATE conversations SET state=? WHERE peer=?', (json.dumps(state_), PEER))
        for action in ['have_app', 'install_app']:
            ev(c, action=action)
            labels = json.dumps(last(c)['options'], ensure_ascii=False)
            assert 'App Livre' in labels and 'App Pago' not in labels and 'R$' not in texts(c)[-1]
        ev(c, action='have_app')
        ev(c, action='other_app')
        ev(c, 'App Pago')
        assert 'não participa do TV Live' in texts(c)[-1]
        assert 'App TV' in texts(c)[-1] and 'R$' not in texts(c)[-1] and '50,00' not in texts(c)[-1]


# ------------------------------------------------------------------ G · comandos Master

def test_master_customer_commands_and_phone_matching():
    with db() as c:
        enable(c)
        cid = client_customer(c, phone='5562988887777', name='Rafael Mendes', expires=(datetime.now(TZ).replace(microsecond=0)).strftime('%d/%m/%Y %H:%M:%S'))
        c.execute('UPDATE customers SET expires=? WHERE id=?', (datetime.fromtimestamp(time.time() + 86400, TZ).strftime('%d/%m/%Y %H:%M:%S'), cid))
        client_customer(c, phone='5562977776666', name='Paula Vencida', expires=datetime.fromtimestamp(time.time() - 5 * 86400, TZ).strftime('%d/%m/%Y %H:%M:%S'))
        c.execute('INSERT INTO orders(customer_id,channel,peer,amount,status,created) VALUES(?,?,?,?,?,?)', (cid, 'whatsapp', '5562988887777@c.us', 3500, 'fulfilled', time.time()))
        for query in ['62988887777', '+55 (62) 98888-7777', '6288887777', '5562988887777']:
            out = master(c, '#cliente ' + query)
            assert 'Rafael Mendes' in out and '+55 (62) 98888-7777' in out and 'R$ 35,00' in out and 'Bloqueado: não' in out, query
        assert 'Não encontrei' in master(c, '#cliente 62911112222')
        out = master(c, '#buscar rafa')
        assert 'Rafael Mendes' in out and 'Paula' not in out
        assert 'Rafael Mendes' in master(c, '#vencendo') and 'Paula' not in master(c, '#vencendo')
        assert 'Paula Vencida' in master(c, '#vencidos')
        help_text = master(c, '#comandos')
        for cmd in ['#cliente', '#buscar', '#vencendo', '#vencidos', '#bloquear', '#desbloquear', '#msg', '#pedidos', '#aprovar', '#recusar', '#resumo', '#assumir']:
            assert cmd in help_text
        out = master(c, '#resumo')
        assert 'Vendas hoje: 1 · R$ 35,00' in out and 'Clientes ativos: 1' in out


def test_master_block_unblock_and_message():
    with db() as c:
        enable(c)
        ev(c, action='home')
        assert 'bloqueado' in master(c, '#bloquear 62 94444-5555')
        before = len(texts(c))
        assert ev(c, 'oi') is None and ev(c, 'oi de novo') is None and ev(c, action='support:human') is None
        after = texts(c)[before:]
        assert len(after) == 1 and 'não está disponível' in after[0]
        assert not tickets(c)
        assert 'desbloqueado' in master(c, '#desbloquear 5562944445555')
        ev(c, 'menu')
        assert 'Como posso ajudar' in texts(c)[-1]
        out = master(c, '#msg 62944445555 Olá Daniela! Seu acesso foi renovado.')
        assert 'Mensagem enviada' in out and texts(c)[-1] == 'Olá Daniela! Seu acesso foi renovado.'
        assert c.execute('SELECT count(*) FROM audit WHERE action="master_message"').fetchone()[0] == 1
        assert 'Use: #msg' in master(c, '#msg 62944445555')


def test_master_orders_use_panel_logic_and_clients_cannot_use_commands():
    with db() as c:
        enable(c)
        ev(c, action='home')
        cid = c.execute('SELECT id FROM customers WHERE phone=?', (CPHONE,)).fetchone()[0]
        o1 = c.execute('INSERT INTO orders(customer_id,channel,peer,amount,status,created) VALUES(?,?,?,?,?,?)', (cid, 'whatsapp', PEER, 4500, 'review', time.time())).lastrowid
        o2 = c.execute('INSERT INTO orders(customer_id,channel,peer,amount,status,created) VALUES(?,?,?,?,?,?)', (cid, 'whatsapp', PEER, 4500, 'awaiting_payment', time.time())).lastrowid
        out = master(c, '#pedidos')
        assert f'#{o1}' in out and f'#{o2}' in out and 'em conferência' in out
        assert 'confirmado' in master(c, f'#aprovar {o1}')
        assert c.execute('SELECT status FROM orders WHERE id=?', (o1,)).fetchone()[0] == 'paid'
        assert 'Pagamento conferido' in texts(c)[-1]
        assert c.execute('SELECT count(*) FROM audit WHERE action="order_paid" AND actor="master"').fetchone()[0] == 1
        assert 'Não foi possível' in master(c, f'#aprovar {o1}')
        assert 'cancelado' in master(c, f'#recusar {o2}')
        assert c.execute('SELECT status FROM orders WHERE id=?', (o2,)).fetchone()[0] == 'cancelled'
        assert 'não encontrado' in master(c, '#aprovar 99999')
        before = c.execute('SELECT count(*) FROM outbox').fetchone()[0]
        ev(c, '#aprovar 1')
        ev(c, '#resumo')
        assert not any('Resumo ·' in t or 'Pagamento do pedido' in t for t in texts(c))
    # Painel continua usando a mesma função.
    with db() as c:
        o3 = c.execute('INSERT INTO orders(customer_id,channel,peer,amount,status,created) VALUES(?,?,?,?,?,?)', (cid, 'whatsapp', PEER, 4500, 'review', time.time())).lastrowid
    with admin() as client:
        assert client.post(f'/api/orders/{o3}/action', json={'action': 'paid'}).status_code == 200
        assert client.post(f'/api/orders/{o3}/action', json={'action': 'paid'}).status_code == 409
        assert client.post('/api/orders/99999/action', json={'action': 'paid'}).status_code == 404


# ------------------------------------------------------------------ fora do horário · recado

def test_offline_escalation_asks_recado_then_notifies_once(monkeypatch):
    at(monkeypatch, 2026, 10, 21, 20, 30)
    with db() as c:
        enable(c)
        ai_on(c)
        c.execute('INSERT OR REPLACE INTO settings VALUES("admin_telegram_peer","123456")')
        ev(c, action='support:human')
        assert '🌙' in texts(c)[-1] and 'offline' in texts(c)[-1]
        r = ev(c, 'Preciso trocar meu plano para 4 telas')
    FakeAI.answer = 'ENCAMINHAR_HUMANO'
    run(r)
    with db() as c:
        t = tickets(c)[0]
        msg = texts(c)[-1]
        assert t['status'] == 'open' and t['offline'] == 1 and t['notice_pending'] == 1
        assert 'offline' in msg and 'amanhã (quinta-feira) às 09h' in msg and 'Deixe seu recado' in msg and f'#{t["id"]}' in msg
        assert texts(c, MASTER_PEER) == []
        ev(c, 'Quero mudar do Premium para o Family com 4 telas a partir de hoje.')
        confirm = texts(c)[-1]
        assert 'Recado registrado' in confirm and f'#{t["id"]}' in confirm and 'retorna amanhã (quinta-feira) às 09h' in confirm
        notices = texts(c, MASTER_PEER)
        assert len(notices) == 1 and 'Fora do horário' in notices[0] and 'Family com 4 telas' in notices[0] and '✉️ Recado' in notices[0]
        assert 'Fora do horário' in texts(c, '123456')[-1]
        # Mais mensagens viram parte do recado, sem novo aviso (máximo 1 extra por hora).
        n_client = len(texts(c))
        ev(c, 'Também quero saber se o valor muda.')
        ev(c, '', media='image')
        t = tickets(c)[0]
        assert 'valor muda' in t['recado'] and '[imagem]' in t['recado'] and 'Recado: [imagem]' in t['summary']
        assert len(texts(c, MASTER_PEER)) == 1 and len(texts(c)) == n_client
        c.execute('UPDATE tickets SET notified=? WHERE id=?', (time.time() - 3700, t['id']))
        ev(c, 'Estou aguardando, obrigado.')
        ev(c, 'Mais um detalhe.')
        notices = texts(c, MASTER_PEER)
        assert len(notices) == 2 and 'Novo recado' in notices[-1]
        assert c.execute('SELECT paused FROM conversations WHERE peer=?', (PEER,)).fetchone()[0] == 1


def test_offline_without_ai_uses_description_as_recado(monkeypatch):
    at(monkeypatch, 2026, 10, 25, 11, 0)  # domingo
    with db() as c:
        enable(c)
        ev(c, action='support:human')
        assert ev(c, 'Meu acesso parou de funcionar ontem à noite') is None
        t = tickets(c)[0]
        assert t['offline'] == 1 and 'parou de funcionar' in t['recado']
        assert 'Recado registrado' in texts(c)[-1] and 'amanhã (segunda-feira) às 09h' in texts(c)[-1]
        assert len(texts(c, MASTER_PEER)) == 1 and 'Fora do horário' in texts(c, MASTER_PEER)[0]


def test_offline_ticket_without_recado_is_flushed_after_minutes(monkeypatch):
    at(monkeypatch, 2026, 10, 21, 22, 0)
    with db() as c:
        enable(c)
        ev(c, action='support:payment')
        ev(c, action='support:human')
        ai_on(c)
        ev(c, 'Paguei e não liberou')
        t = tickets(c)[0]
        assert t['offline'] == 1
        # O texto que o cliente acabou de escrever já conta como recado.
        assert 'Paguei' in t['recado'] and len(texts(c, MASTER_PEER)) == 1
        c.execute('DELETE FROM tickets');c.execute('DELETE FROM outbox');c.execute('UPDATE conversations SET paused=0,state="{}"')
        c.execute('INSERT INTO tickets(customer_id,channel,peer,category,summary,created,offline,notice_pending) VALUES(NULL,"whatsapp",?,"Atendimento","x",?,1,1)', (PEER, time.time() - 700))
        c.execute('INSERT INTO tickets(customer_id,channel,peer,category,summary,created,offline,notice_pending) VALUES(NULL,"whatsapp",?,"Outro","y",?,1,1)', (PEER, time.time() - 60))
        assert flush_pending(c) == 1
        notice = texts(c, MASTER_PEER)[-1]
        assert 'Fora do horário' in notice and 'ainda não deixou recado' in notice


def test_online_handoff_unchanged_and_team_reply_stops_recado_mode(monkeypatch):
    with db() as c:
        enable(c)
        ev(c, action='support:human')
        ev(c, 'Preciso de ajuda com meu acesso')
        t = tickets(c)[0]
        assert t['offline'] == 0 and 'Solicitação #' in texts(c)[-1] and 'atende agora' in texts(c)[-1]
        assert len(texts(c, MASTER_PEER)) == 1
    at(monkeypatch, 2026, 10, 21, 23, 0)
    with db() as c:
        c.execute('DELETE FROM tickets');c.execute('UPDATE conversations SET paused=0,state="{}"')
        ev(c, action='support:human')
        ev(c, 'Meu app não abre')
        tid = tickets(c)[0]['id']
        c.execute('INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,"outgoing","Oi! Já estou vendo",?)', (tid, time.time()))
        before = len(texts(c, MASTER_PEER))
        ev(c, 'Obrigado!')
        assert 'Obrigado' not in tickets(c)[0]['recado'] and len(texts(c, MASTER_PEER)) == before
