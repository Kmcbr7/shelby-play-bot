from app import support_ai
from app.db import db, init_db, setting
from app.flow import HOME, PRODUCTS, SERVICES, greeting_parts


def _customer(c, ever_client=1):
    cid = c.execute(
        "INSERT INTO customers(phone,name,ever_client,plan,expires,devices) VALUES(?,?,?,?,?,?)",
        ('5511999990000', 'João Silva', ever_client, 'Premium', '31/12/2026', 2),
    ).lastrowid
    return c.execute('SELECT * FROM customers WHERE id=?', (cid,)).fetchone()


def test_madrugada_sem_mudar_menu():
    assert greeting_parts(0) == ('🌌', 'Boa madrugada')
    assert greeting_parts(4) == ('🌌', 'Boa madrugada')
    assert [a for a, _ in HOME] == ['products', 'services', 'client_area', 'support']
    assert [a for a, _ in PRODUCTS] == ['apps', 'modified_apps', 'ready_flows', 'courses_ebooks', 'ai_prompts', 'scripts', 'faq:products', 'home']
    assert [a for a, _ in SERVICES] == ['tv_services', 'programming', 'development', 'web_design', 'automation', 'pc_maintenance', 'other_service', 'faq:services', 'home']


def test_conhecimento_usa_menu_real_e_dados_do_cliente():
    with db() as c:
        customer = _customer(c)
        c.execute(
            "INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,created) VALUES(?,?,?,?,?,?,?)",
            (customer['id'], 'whatsapp', 'peer', 'renewal', 4500, 'review', 1),
        )
        k = support_ai.knowledge(c, customer, 'whatsapp')
    for trecho in [
        'MENU PRINCIPAL ATUAL', '🛍️ Produtos', '💼 Serviços', '👤 Área do Cliente', '🛠️ Suporte',
        'Apps modificados', 'Prompts para IA', 'Bots e automações', 'Assistência Técnica', 'Bot Gestor',
        'Reenviar meus acessos', 'Pagamento ou pedido', 'João Silva', 'Premium', 'aguardando conferência da equipe',
    ]:
        assert trecho in k
    for antigo in ['🎁 Experimentar (teste grátis)', '📲 Apps premium (ativação', '🔄 Renovar acesso ·']:
        assert antigo not in k
    assert 'lista de espera' not in k.lower()


def test_instrucoes_diagnosticam_e_nao_inventam():
    prompt = support_ai.DEFAULT_INSTRUCTIONS
    assert 'Diagnóstico técnico' in prompt
    assert 'menu atual' in prompt
    assert 'Nunca confirme pagamento' in prompt
    assert '🎁 Experimentar' not in prompt and '📲 Apps premium' not in prompt


def test_botoes_por_intencao_usam_acoes_existentes():
    with db() as c:
        customer = _customer(c)
        assert support_ai.suggestions(c, customer, 'perdi meus acessos, pode reenviar?')[0][0] == 'ca_access'
        assert support_ai.suggestions(c, customer, 'quando vence meu plano?')[0][0] == 'ca_plan'
        assert support_ai.suggestions(c, customer, 'paguei o Pix e não caiu')[0][0] == 'support:payment'
        assert support_ai.suggestions(c, customer, 'quero renovar')[0][0] == 'renew'
        assert support_ai.suggestions(c, customer, 'preciso de automação para WhatsApp')[0][0] == 'services'
        assert support_ai.suggestions(c, customer, 'vocês têm scripts?')[0][0] == 'products'


def test_modelo_usa_raciocinio_medio_sem_trocar_provedor(monkeypatch):
    captured = {}
    class Response:
        def raise_for_status(self): pass
        def json(self): return {'choices': [{'message': {'content': 'Resposta de teste'}}]}
    class Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, url, headers=None, json=None):
            captured.update(url=url, body=json)
            return Response()
    monkeypatch.setattr('app.support_ai.httpx.Client', Client)
    with db() as c:
        from app.security import encrypt
        c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_provider','gemini')")
        c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_model','')")
        c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_key',?)", (encrypt('mock-key'),))
        assert support_ai.call_model(c, [{'role': 'user', 'content': 'oi'}]) == 'Resposta de teste'
    assert captured['body']['model'] == support_ai.PROVIDERS['gemini']['model']
    assert captured['body']['reasoning_effort'] == 'medium'
    assert captured['body']['max_tokens'] == 1800


def test_instrucao_padrao_antiga_e_atualizada_sem_apagar_personalizada():
    with db() as c:
        c.execute("UPDATE settings SET value=? WHERE key='support_ai_instructions'", (support_ai.PREVIOUS_DEFAULT_INSTRUCTIONS,))
    init_db()
    with db() as c:
        assert setting(c, 'support_ai_instructions') == support_ai.DEFAULT_INSTRUCTIONS
        c.execute("UPDATE settings SET value='Minhas regras' WHERE key='support_ai_instructions'")
    init_db()
    with db() as c:
        assert setting(c, 'support_ai_instructions') == 'Minhas regras'


# --- Momento certo: a IA nunca atropela o fluxo/listmenu ---
import json as _json
from app.flow import handle as _handle
from app.security import encrypt as _encrypt

_PEER = '5562955554444@c.us'
_n = [0]

def _ev(c, text='', action=''):
    _n[0] += 1
    return _handle(c, dict(channel='whatsapp', peer=_PEER, event_id=f'ia-timing:{_n[0]}',
                           verified_phone='5562955554444', name='João Silva', text=text, action=action))

def _ai_on(c):
    c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_enabled','true')")
    c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_provider','gemini')")
    c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_key',?)", (_encrypt('mock-key'),))

def _state(c):
    return _json.loads(c.execute('SELECT state FROM conversations WHERE peer=?', (_PEER,)).fetchone()[0])

def _set_state(c, state):
    _ev(c, action='home')
    c.execute('UPDATE conversations SET state=? WHERE peer=?', (_json.dumps(state), _PEER))

def test_ia_so_entra_pelo_suporte_nunca_por_texto_livre_no_menu():
    with db() as c:
        _ai_on(c)
        _ev(c, action='home')
        # Texto livre no meio da navegação NÃO chama a IA: menu responde.
        r = _ev(c, 'Quanto custa o plano para uma TV?')
        assert not (r and r.get('support_ai')) and _state(c).get('await') != 'ai_pending'
        r = _ev(c, 'quero falar com um atendente')
        assert not (r and r.get('support_ai')) and _state(c).get('await') != 'ai_pending'
        # Voltar ao menu cancela a IA pendente e limpa o contexto dela.
        _ev(c, action='home')
        st = _state(c)
        assert 'ai_job' not in st and st.get('await') != 'ai_pending' and 'ai_history' not in st
        # Suporte: só entra depois que a pessoa descreve.
        _ev(c, action='support')
        assert _state(c).get('await') != 'ai_pending'
        _ev(c, action='support:app')
        assert _state(c).get('await') == 'human'
        r = _ev(c, 'O aplicativo não abre na minha Samsung')
        assert r and r.get('support_ai')


def test_ia_nao_atropela_cadastro_pix_teste_nem_escolha():
    with db() as c:
        _ai_on(c)
        # Cadastro aguardando dado: texto é dado, não dúvida para a IA.
        _set_state(c, {'await': 'profile_name', 'options': []})
        r = _ev(c, 'João Silva')
        assert not (r and r.get('support_ai'))
        # Pix/comprovante aguardando envio.
        _set_state(c, {'await': 'proof', 'order': 999999, 'options': []})
        r = _ev(c, 'segue o comprovante')
        assert not (r and r.get('support_ai'))
        # Teste aguardando nome do app/modelo: resposta determinística, sem IA.
        _set_state(c, {'await': 'app_name', 'trial_device': 'tv', 'brand': 'Samsung', 'options': []})
        r = _ev(c, 'Aplicativo Desconhecido')
        assert not (r and r.get('support_ai')) and _state(c).get('await') != 'ai_pending'
        _set_state(c, {'await': 'model', 'trial_device': 'tv', 'brand': 'Samsung', 'options': []})
        r = _ev(c, 'Samsung TU8000')
        assert not (r and r.get('support_ai')) and _state(c).get('await') != 'ai_pending'
        # Escolha de serviço no listmenu não chama a IA; só mostra detalhe + Suporte.
        _ev(c, action='home')
        r = _ev(c, action='svc_automation:whatsapp')
        assert not (r and r.get('support_ai')) and _state(c).get('await') != 'ai_pending'
        # Botão de ajuda na instalação pede descrição antes de qualquer IA.
        _set_state(c, {'trial_device': 'tv', 'brand': 'Samsung', 'app_name': 'App Livre', 'options': []})
        r = _ev(c, action='install_human')
        assert not (r and r.get('support_ai')) and _state(c).get('await') == 'human'


def test_tirar_duvidas_no_fim_dos_submenus_com_contexto():
    from app.flow import PRODUCTS, SERVICES, TV_SERVICES, SERVICE_MENUS, HOME
    # Menu principal mantido como está por enquanto; reajuste depois com o usuário.
    assert HOME[-1] == ['support', '🛠️ Suporte']
    for menu in [PRODUCTS, SERVICES, TV_SERVICES, *SERVICE_MENUS.values()]:
        labels = [label for _, label in menu]
        assert labels.count('❓ Tirar dúvidas') == 1
        assert not any('Tirar dúvidas /' in label or '/ Suporte' in label for label in labels)
        # Item final de conteúdo: só voltar/menu depois dele.
        idx = labels.index('❓ Tirar dúvidas')
        assert all('↩️' in label for label in labels[idx + 1:])
        assert len(menu) <= 10  # limite da lista do WhatsApp
    with db() as c:
        _ai_on(c)
        _ev(c, action='automation')
        _ev(c, action='faq:automation')
        st = _state(c)
        assert st['await'] == 'human' and st['support_path'] is True
        assert st['faq_context'] == 'Bots e automações'
        assert st['faq_tutorial_category'] == 'bots_automacoes'
        r = _ev(c, 'Vocês automatizam o atendimento do meu WhatsApp?')
        assert r and r.get('support_ai')
        # Item de serviço leva o contexto completo.
        _ev(c, action='home')
        _ev(c, action='faq:svc_automation:whatsapp')
        assert _state(c)['faq_context'] == '🤖 Bots e automações · 💬 Automação para WhatsApp'
        # Texto livre fora do caminho continua sem IA.
        _ev(c, action='home')
        r = _ev(c, 'Quanto custa automatizar meu WhatsApp?')
        assert not (r and r.get('support_ai'))
