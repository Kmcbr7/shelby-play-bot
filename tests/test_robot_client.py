import hashlib
import time

from fastapi.testclient import TestClient

from app.config import WORKER_TOKEN
from app.db import db
from app.main import app
from app.security import hash_password


def admin(client):
    with db() as c:
        c.execute('INSERT INTO admins(email,password) VALUES(?,?)',
                  ('owner@example.com', hash_password('password-long-enough')))
    client.post('/auth/login', headers={'Origin': 'http://testserver'},
                json={'email': 'owner@example.com', 'password': 'password-long-enough'})
    return {'Origin': 'http://testserver',
            'X-CSRF-Token': client.get('/api/session').json()['csrf']}


def as_client(client, customer_id):
    """Sessão do cliente como o login por código cria (cookie shelby_cliente)."""
    token = 'token-cliente-' + str(customer_id)
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES('client_area_enabled','true')")
        c.execute('INSERT OR REPLACE INTO client_sessions(token,customer_id,created,expires,ip) '
                  'VALUES(?,?,?,?,?)',
                  (hashlib.sha256(token.encode()).hexdigest(), customer_id,
                   time.time(), time.time() + 86400, ''))
    client.cookies.set('shelby_cliente', token)
    client.cookies.delete('shelby_session')
    return {'Origin': 'http://testserver'}


def make_customer(name, phone):
    with db() as c:
        return c.execute('INSERT INTO customers(phone,name,ever_client) VALUES(?,?,1)',
                         (phone, name)).lastrowid


def test_plans_seeded_and_master_edits_without_code():
    with TestClient(app) as client:
        h = admin(client)
        data = client.get('/api/robot-plans').json()
        plans = {p['slug']: p for p in data['plans']}
        assert plans['essencial']['price_launch'] == 3499
        assert plans['essencial']['price_base'] == 4990
        assert plans['essencial']['max_groups'] == 3
        assert plans['profissional']['max_groups'] == 5
        assert plans['completo']['max_groups'] == 10
        assert plans['completo']['forwarding'] is True
        edited = client.put(f"/api/robot-plans/{plans['essencial']['id']}", headers=h, json={
            'name': 'Essencial', 'price_launch': 3999, 'price_base': 5490,
            'max_robots': 1, 'max_groups': 4, 'forwarding': False, 'active': True}).json()
        assert edited['plan']['price_launch'] == 3999 and edited['plan']['max_groups'] == 4


def test_client_isolation_limits_and_no_master_access():
    with TestClient(app) as client:
        h = admin(client)
        plans = {p['slug']: p for p in client.get('/api/robot-plans').json()['plans']}
        ana = make_customer('Ana', '5562999990001')
        bia = make_customer('Bia', '5562999990002')
        for cid in (ana, bia):
            r = client.post('/api/robot-subscriptions', headers=h, json={
                'customer_id': cid, 'plan_id': plans['essencial']['id'], 'days': 30,
                'action': 'activate'})
            assert r.status_code == 200 and r.json()['subscription']['status'] == 'active'

        hc = as_client(client, ana)
        mine = client.get('/api/cliente/robos').json()
        assert mine['subscription']['plan_name'] == 'Essencial'
        assert mine['robots'] == [] and mine['payment'] == 'manual'
        created = client.post('/api/cliente/robos', headers=hc, json={'profile': 'sakura_v6'})
        assert created.status_code == 200
        rid = created.json()['id']
        assert 'logs' not in created.json()  # terminal é só do Master
        # Limite de robôs do Essencial (1) e encaminhamento fora do plano.
        assert client.post('/api/cliente/robos', headers=hc,
                           json={'profile': 'akame'}).status_code == 409
        # Configurar, trocar sem desconectar e ações do próprio robô.
        cfg = client.put(f'/api/cliente/robos/{rid}/config', headers=hc, json={
            'name': 'Sakura da Ana', 'prefix': '!', 'owner_name': 'Ana',
            'owner_number': '5562999990001', 'bot_number': '5562999991111',
            'authorized_admins': [{'name': 'Ajuda', 'number': '5562999992222'}],
            'antilink': True})
        assert cfg.status_code == 200 and cfg.json()['config']['owner_name'] == 'Ana'
        switched = client.post(f'/api/cliente/robos/{rid}/switch', headers=hc,
                               json={'profile': 'takeshi'})
        assert switched.status_code == 200 and switched.json()['id'] == rid
        assert client.post(f'/api/cliente/robos/{rid}/action', headers=hc,
                           json={'action': 'pause'}).status_code == 200
        # Cliente nunca apaga, nunca sobe arquivo, nunca entra no Master.
        assert client.post(f'/api/cliente/robos/{rid}/action', headers=hc,
                           json={'action': 'reset'}).status_code == 403
        assert client.get('/api/robots').status_code in (401, 403)
        assert client.get('/api/robot-plans').status_code in (401, 403)
        assert client.post(f'/api/robots/{rid}/delete', headers=hc,
                           json={'confirm_name': 'Sakura da Ana'}).status_code in (401, 403)

        # Outra cliente não vê nem mexe no robô da Ana.
        hb = as_client(client, bia)
        assert client.get('/api/cliente/robos').json()['robots'] == []
        assert client.post(f'/api/cliente/robos/{rid}/action', headers=hb,
                           json={'action': 'resume'}).status_code == 404
        assert client.put(f'/api/cliente/robos/{rid}/config', headers=hb,
                          json={'name': 'Invadido'}).status_code == 404
        assert client.get(f'/api/cliente/robos/{rid}/groups').status_code == 404


def test_group_limit_expiry_pauses_and_renewal_restores():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        plans = {p['slug']: p for p in client.get('/api/robot-plans').json()['plans']}
        cid = make_customer('Caio', '5562999990003')
        client.post('/api/robot-subscriptions', headers=h, json={
            'customer_id': cid, 'plan_id': plans['essencial']['id'], 'days': 30,
            'action': 'activate'})
        hc = as_client(client, cid)
        rid = client.post('/api/cliente/robos', headers=hc,
                          json={'profile': 'akame'}).json()['id']
        client.post(f'/internal/accounts/{rid}/groups', headers=worker, json={
            'full': True, 'items': [
                {'peer': f'12036300000000000{i}@g.us', 'name': f'Grupo {i}', 'available': True}
                for i in range(1, 6)]})
        peers = [f'12036300000000000{i}@g.us' for i in range(1, 5)]
        over = client.put(f'/api/cliente/robos/{rid}/groups', headers=hc, json={'peers': peers})
        assert over.status_code == 409  # Essencial: até 3 grupos
        ok = client.put(f'/api/cliente/robos/{rid}/groups', headers=hc, json={'peers': peers[:3]})
        assert ok.status_code == 200 and ok.json()['groups_used'] == 3

        # Venceu: pausa sozinho, worker recebe pausado, configuração guardada.
        with db() as c:
            c.execute('UPDATE robot_subscriptions SET expires_at=? WHERE customer_id=?',
                      (time.time() - 60, cid))
        mine = client.get('/api/cliente/robos').json()
        assert mine['subscription']['status'] == 'expired'
        assert mine['robots'][0]['status'] == 'paused'
        assert mine['robots'][0]['groups_protected'] == 3
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['robot']['state'] == 'paused'
        assert client.post(f'/api/cliente/robos/{rid}/action', headers=hc,
                           json={'action': 'resume'}).status_code == 403

        # Pedido de renovação -> Master libera manualmente -> volta como estava.
        req = client.post('/api/cliente/robos/renovar', headers=hc,
                          json={'plan_id': plans['profissional']['id']}).json()
        assert req['ok'] and req['amount'] == plans['profissional']['price_launch']
        # Volta a ser Master para decidir o pedido.
        client.cookies.delete('shelby_cliente')
        client.post('/auth/login', headers={'Origin': 'http://testserver'},
                    json={'email': 'owner@example.com', 'password': 'password-long-enough'})
        h = {'Origin': 'http://testserver',
             'X-CSRF-Token': client.get('/api/session').json()['csrf']}
        decided = client.post(f"/api/robot-requests/{req['request']}/decide", headers=h,
                              json={'approve': True, 'days': 30}).json()
        assert decided['subscription']['status'] == 'active'
        assert decided['subscription']['plan_name'] == 'Profissional'
        hc = as_client(client, cid)
        mine = client.get('/api/cliente/robos').json()
        assert mine['robots'][0]['status'] != 'paused'
        assert mine['robots'][0]['groups_protected'] == 3


def test_master_assigns_existing_robot_and_suspends():
    with TestClient(app) as client:
        h = admin(client)
        plans = {p['slug']: p for p in client.get('/api/robot-plans').json()['plans']}
        robot = client.post('/api/robots', headers=h, json={'profile': 'venom'}).json()
        # Libera criando o cliente na hora (nome + telefone).
        sub = client.post('/api/robot-subscriptions', headers=h, json={
            'name': 'Duda', 'phone': '62 99999-0004', 'plan_id': plans['completo']['id'],
            'days': 30, 'action': 'activate'}).json()
        cid = sub['customer_id']
        assert sub['subscription']['forwarding'] is True
        assigned = client.post(f'/api/robot-subscriptions/{cid}/assign', headers=h,
                               json={'account_id': robot['id'], 'assign': True}).json()
        assert assigned['robots'] == [robot['id']]
        hc = as_client(client, cid)
        assert [r['id'] for r in client.get('/api/cliente/robos').json()['robots']] == [robot['id']]
        # Suspender pelo Master pausa o robô do cliente.
        client.cookies.delete('shelby_cliente')
        client.post('/auth/login', headers={'Origin': 'http://testserver'},
                    json={'email': 'owner@example.com', 'password': 'password-long-enough'})
        h = {'Origin': 'http://testserver',
             'X-CSRF-Token': client.get('/api/session').json()['csrf']}
        client.post('/api/robot-subscriptions', headers=h, json={
            'customer_id': cid, 'plan_id': plans['completo']['id'], 'days': 30,
            'action': 'suspend'})
        hc = as_client(client, cid)
        mine = client.get('/api/cliente/robos').json()
        assert mine['subscription']['status'] == 'suspended'
        assert mine['robots'][0]['status'] == 'paused'


def test_credits_packs_costs_extras_and_manual_release():
    with TestClient(app) as client:
        h = admin(client)
        data = client.get('/api/robot-plans').json()
        assert [p['coins'] for p in data['credit_packs']] == [250, 500, 1000]
        assert data['credit_costs']['groups_cost'] == 5
        pack = data['credit_packs'][0]
        edited = client.put(f"/api/robot-credit-packs/{pack['id']}", headers=h,
                            json={'coins': 300, 'price': 3490, 'active': True}).json()
        assert edited['credit_packs'][0]['coins'] == 300
        # Compra mínima de 250 Shelby Coins: Master não salva pacote menor.
        assert client.put(f"/api/robot-credit-packs/{pack['id']}", headers=h,
                          json={'coins': 249, 'price': 3490,
                                'active': True}).status_code == 422
        costs = client.put('/api/robot-credit-costs', headers=h, json={
            'groups_cost': 5, 'groups_amount': 2, 'robot_cost': 10,
            'forwarding_cost': 10}).json()
        assert costs['credit_costs']['groups_amount'] == 2
        plans = {p['slug']: p for p in data['plans']}
        cid = make_customer('Eva', '5562999990005')
        client.post('/api/robot-subscriptions', headers=h, json={
            'customer_id': cid, 'plan_id': plans['essencial']['id'], 'days': 30,
            'action': 'activate'})
        hc = as_client(client, cid)
        mine = client.get('/api/cliente/robos').json()
        assert mine['credits'] == 0 and mine['subscription']['max_groups_eff'] == 3
        # Sem saldo, extra não sai.
        assert client.post('/api/cliente/robos/extras', headers=hc,
                           json={'kind': 'groups'}).status_code == 409
        # Pedido de compra -> Master libera manualmente -> saldo entra.
        req = client.post('/api/cliente/robos/creditos', headers=hc,
                          json={'pack_id': pack['id']}).json()
        assert req['coins'] == 300
        client.cookies.delete('shelby_cliente')
        client.post('/auth/login', headers={'Origin': 'http://testserver'},
                    json={'email': 'owner@example.com', 'password': 'password-long-enough'})
        h = {'Origin': 'http://testserver',
             'X-CSRF-Token': client.get('/api/session').json()['csrf']}
        decided = client.post(f"/api/robot-requests/{req['request']}/decide", headers=h,
                              json={'approve': True}).json()
        assert decided['credits'] == 300
        hc = as_client(client, cid)
        extra = client.post('/api/cliente/robos/extras', headers=hc,
                            json={'kind': 'groups'}).json()
        assert extra['credits'] == 295
        assert extra['subscription']['max_groups_eff'] == 5
        mine = client.get('/api/cliente/robos').json()
        assert mine['credits'] == 295 and 'groups' in mine['subscription']['extras']


def test_banners_notices_and_profile_theme():
    with TestClient(app) as client:
        h = admin(client)
        data = client.get('/api/robot-plans').json()
        assert len(data['banners']) >= 3
        b = client.post('/api/robot-banners', headers=h, json={
            'title': 'Novidade Shelby', 'text': 'Texto do banner',
            'cta_label': 'Ver créditos', 'cta_section': 'creditos', 'active': True}).json()
        assert any(x['title'] == 'Novidade Shelby' for x in b['banners'])
        ana = make_customer('Fabi', '5562999990006')
        bia = make_customer('Gabi', '5562999990007')
        client.post('/api/robot-notices', headers=h, json={
            'title': 'Aviso geral', 'text': 'Para todos'})
        client.post('/api/robot-notices', headers=h, json={
            'customer_id': ana, 'title': 'Só para Fabi', 'text': 'Particular'})
        hc = as_client(client, ana)
        mine = client.get('/api/cliente/robos').json()
        titles = [n['title'] for n in mine['notices']]
        assert 'Aviso geral' in titles and 'Só para Fabi' in titles
        assert any(x['title'] == 'Novidade Shelby' for x in mine['banners'])
        nid = [n for n in mine['notices'] if n['title'] == 'Só para Fabi'][0]['id']
        assert client.post(f'/api/cliente/robos/avisos/{nid}/ler', headers=hc).status_code == 200
        mine = client.get('/api/cliente/robos').json()
        assert [n for n in mine['notices'] if n['id'] == nid][0]['read'] is True
        hb = as_client(client, bia)
        titles = [n['title'] for n in client.get('/api/cliente/robos').json()['notices']]
        assert 'Só para Fabi' not in titles and 'Aviso geral' in titles
        # Perfil + tema claro salvo por cliente, sem vazar para outra.
        hc = as_client(client, ana)
        r = client.put('/api/cliente/robos/perfil', headers=hc,
                       json={'display_name': 'Fabi VIP', 'theme': 'light'}).json()
        assert r['profile'] == {'display_name': 'Fabi VIP', 'theme': 'light'}
        assert client.get('/api/cliente/robos').json()['profile']['theme'] == 'light'
        hb = as_client(client, bia)
        assert client.get('/api/cliente/robos').json()['profile']['theme'] == 'dark'
        assert client.put('/api/cliente/robos/perfil', headers=hb,
                          json={'theme': 'neon'}).status_code == 422


def test_public_plans_and_real_robot_showcase_images():
    with TestClient(app) as client:
        public = client.get('/api/cliente/planos-robos')
        assert public.status_code == 200
        assert {p['slug'] for p in public.json()['plans']} >= {'essencial', 'profissional', 'completo'}
        assert public.json()['credit_packs']
        cid = make_customer('Vitrine', '5562999990009')
        as_client(client, cid)
        catalog = client.get('/api/cliente/robos').json()['catalog']
        assert {m['name'] for m in catalog} >= {'Akame Bot V10', 'Sakura Bot V6', 'ZapGram'}
        assert all(m['image'].startswith('/api/cliente/robos/avatar/') and m['description'] for m in catalog)
        photo = client.get(catalog[0]['image'])
        assert photo.status_code == 200 and photo.headers['content-type'].startswith('image/')
        assert len(photo.content) > 1000


def test_master_client_area_separate_from_robots_page():
    """Robôs de grupos = só bots dele; gestão do cliente em área própria."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    panel = (root / 'app/templates/panel.html').read_text()
    plans_js = (root / 'app/static/shelby-play/robot-plans-pro.js').read_text()
    panel_js = (root / 'app/static/shelby-play/panel.js').read_text()
    sidebar_js = (root / 'app/static/shelby-play/sidebar-pro.js').read_text()
    assert 'data-page="clientarea"' in panel and 'Área do cliente' in panel
    assert "clientarea:" in panel_js and 'shelbyClientAreaPage' in panel_js
    # Área do cliente na parte comercial, logo depois de Clientes;
    # fora de Automações, onde fica só Robôs de grupos.
    assert "'dashboard', 'customers', 'clientarea', 'orders'" in sidebar_js
    assert "'robots', 'clientarea'" not in sidebar_js
    # Menu como estava antes da reorganização rejeitada: Automações com
    # robôs, estúdio, tutoriais, integrações, serviços e conexões.
    assert "pages: ['robots', 'studio', 'tutorials', 'integrations', 'services', 'connections']" in sidebar_js
    assert "label: 'Conteúdo e suporte'" not in sidebar_js
    assert "pages: ['plans', 'trials', 'apps']" in sidebar_js
    assert "'portal'" not in sidebar_js
    assert "pages: ['settings', 'audit']" in sidebar_js
    assert panel.index('data-page="customers"') < panel.index('data-page="clientarea"') < panel.index('data-page="orders"')
    # Nada de planos/clientes pendurados na página dos bots.
    assert 'rb-wrap' not in plans_js
    assert 'window.shelbyClientAreaPage' in plans_js
    for tab in ('planos', 'clientes', 'coins', 'avisos', 'portal'):
        assert f"tab === '{tab}'" in plans_js or f"['{tab}'" in plans_js
    # Unificado: Portal de autoatendimento é aba da Área do cliente,
    # sem item duplicado no menu; rodapé 2026–2027 em todas as páginas.
    studio_js = (root / 'app/static/shelby-play/studio.js').read_text()
    assert "add('portal'" not in studio_js
    assert 'window.shelbyPortalPage' in studio_js
    assert 'Portal de autoatendimento' in plans_js
    for tpl in ('panel.html', 'login.html', 'cliente.html'):
        html = (root / 'app/templates' / tpl).read_text()
        assert html.count('© 2026–2027 Shelby Systems. Todos os direitos reservados.') == 1, tpl
