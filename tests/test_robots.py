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


def test_robot_area_catalog_create_and_isolation():
    with TestClient(app) as client:
        h = admin(client)
        data = client.get('/api/robots').json()
        assert [c['profile'] for c in data['catalog']] == ['akame', 'venom', 'lady', 'uzumaki', 'sakura', 'sakura_v6', 'aleatory', 'takeshi', 'consultas', 'consultas_telegram', 'zapgram']
        assert data['robots'] == []
        created = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        assert created['name'] == 'Akame Bot V10' and created['channel'] == 'whatsapp'
        assert created['config']['profile'] == 'akame'
        assert created['config']['antilink'] is True and created['config']['prefix'] == '.'  # prefixo original da Akame
        # Cada um no seu quadrado: robô não aparece nas contas de atendimento/Marketing.
        assert client.get('/api/accounts').json() == []
        with db() as c:
            row = dict(c.execute('SELECT * FROM service_accounts WHERE id=?',
                                 (created['id'],)).fetchone())
        assert row['purpose'] == 'robots' and row['attendance'] == 0 and row['marketing'] == 0


def test_robot_pair_code_flow_and_worker_config():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'venom'}).json()
        rid = robot['id']
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'pair', 'phone': '123'}).status_code == 422
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'pair', 'phone': '5562999998888'}).status_code == 200
        commands = client.get(f'/internal/accounts/{rid}/commands', headers=worker).json()
        assert commands[0]['action'] == 'pair' and commands[0]['phone'] == '5562999998888'
        client.post(f'/internal/accounts/{rid}/heartbeat', headers=worker, json={
            'status': 'code_required', 'pair_code': 'ABCD-1234',
            'pair_created': time.time(), 'identity': '', 'detail': ''})
        listed = client.get('/api/robots').json()['robots'][0]
        assert listed['pair_code'] == 'ABCD-1234' and listed['status'] == 'code_required'
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['purpose'] == 'robots' and config['attendance'] is False
        assert config['marketing'] is False and config['robot']['groups'] == []


def test_robot_groups_selection_and_toggles_sync_with_commands():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        rid = robot['id']
        client.post(f'/internal/accounts/{rid}/groups', headers=worker, json={
            'full': True, 'items': [
                {'peer': '120363000000000001@g.us', 'name': 'Grupo de clientes', 'available': True},
                {'peer': '120363000000000002@g.us', 'name': 'Grupo da família', 'available': True},
            ]})
        groups = client.get(f'/api/robots/{rid}/groups').json()
        assert [g['protected'] for g in groups] == [False, False]
        saved = client.put(f'/api/robots/{rid}/groups', headers=h,
                           json={'peers': ['120363000000000001@g.us', '999@g.us']}).json()
        assert saved['protected'] == 1  # peer desconhecido é ignorado
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['robot']['groups'] == ['120363000000000001@g.us']
        # Interruptor no painel.
        client.put(f'/api/robots/{rid}/config', headers=h, json={
            'antilink': False, 'welcome': True, 'antispam': True, 'interactions': False})
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['robot']['antilink'] is False and config['robot']['interactions'] is False
        # Comando no grupo (!antilink on) reflete no painel.
        client.post(f'/internal/accounts/{rid}/robot-config', headers=worker,
                    json={'antilink': True})
        listed = client.get('/api/robots').json()['robots'][0]
        assert listed['config']['antilink'] is True and listed['groups_protected'] == 1


def test_robot_event_never_reaches_attendance():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        result = client.post(f"/internal/accounts/{robot['id']}/events", headers=worker, json={
            'channel': 'whatsapp', 'peer': '5562999998888@c.us',
            'event_id': 'robot-1', 'name': 'Alguém', 'text': 'oi'}).json()
        assert result == {'ok': True, 'ignored': True}
        with db() as c:
            assert c.execute('SELECT count(*) FROM customers').fetchone()[0] == 0
            assert c.execute('SELECT count(*) FROM outbox').fetchone()[0] == 0


def test_zapgram_robot_requires_exclusive_token_and_no_telegram_placeholder():
    with TestClient(app) as client:
        h = admin(client)
        assert client.post('/api/robots', headers=h,
                           json={'profile': 'zapgram', 'token': 'invalido'}).status_code == 422
        token = '123456789:AAEexemploDeTokenParaTeste1234567890'
        created = client.post('/api/robots', headers=h,
                              json={'profile': 'zapgram', 'token': token})
        assert created.status_code == 200
        assert token not in created.text
        # Mesmo token de novo: recusado, bot exclusivo para os grupos.
        assert client.post('/api/robots', headers=h,
                           json={'profile': 'zapgram', 'token': token}).status_code == 409
        # Placeholder antigo saiu da lista: perfil 'telegram' não cria mais.
        assert client.post('/api/robots', headers=h,
                           json={'profile': 'telegram', 'token': token}).status_code == 422
        # Código de pareamento é só WhatsApp.
        rid = created.json()['id']
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'pair', 'phone': '5562999998888'}).status_code == 409


def test_robot_master_config_name_prefix_numbers():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        rid = robot['id']
        assert robot['config']['prefix'] == '.' and robot['config']['state'] == 'running'
        saved = client.put(f'/api/robots/{rid}/config', headers=h, json={
            'name': 'Shelby Guard', 'prefix': '.',
            'owner_name': 'Káryston', 'owner_number': '+55 62 99999-8888', 'bot_number': '5562988887777'}).json()
        assert saved['name'] == 'Shelby Guard'
        assert saved['config']['prefix'] == '.'
        assert saved['config']['owner_name'] == 'Káryston'
        assert saved['config']['owner_number'] == '5562999998888'
        assert saved['config']['bot_number'] == '5562988887777'
        # Interruptores não foram mexidos ao salvar só a configuração.
        assert saved['config']['antilink'] is True
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['robot']['prefix'] == '.'
        assert config['robot']['owner_name'] == 'Káryston'
        assert config['robot']['owner_number'] == '5562999998888'
        assert client.put(f'/api/robots/{rid}/config', headers=h,
                          json={'prefix': 'abc'}).status_code == 422
        assert client.put(f'/api/robots/{rid}/config', headers=h,
                          json={'owner_number': '123'}).status_code == 422
        # Admin autorizado (cliente do aluguel): nome + número, sem senha.
        saved = client.put(f'/api/robots/{rid}/config', headers=h, json={
            'authorized_admins': [{'name': 'Cliente', 'number': '+55 62 97777-6666'},
                                  {'name': 'Cliente', 'number': '5562977776666'}]}).json()
        assert saved['config']['authorized_admins'] == [
            {'name': 'Cliente', 'number': '5562977776666'}]
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['robot']['authorized_admins'][0]['number'] == '5562977776666'
        assert client.put(f'/api/robots/{rid}/config', headers=h, json={
            'authorized_admins': [{'name': 'X', 'number': '123'}]}).status_code == 422
        # Remover a lista revoga.
        saved = client.put(f'/api/robots/{rid}/config', headers=h,
                           json={'authorized_admins': []}).json()
        assert saved['config']['authorized_admins'] == []


def test_robot_pause_resume_stop_restart():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'venom'}).json()
        rid = robot['id']
        for action, state in [('pause', 'paused'), ('resume', 'running'),
                              ('stop', 'stopped'), ('restart', 'running')]:
            assert client.post(f'/api/robots/{rid}/action', headers=h,
                               json={'action': action}).status_code == 200
            listed = client.get('/api/robots').json()['robots'][0]
            assert listed['config']['state'] == state
            assert listed['status'] == state or state == 'running'
        actions = []
        for _ in range(4):  # worker pega um comando por vez e confirma
            batch = client.get(f'/internal/accounts/{rid}/commands', headers=worker).json()
            assert len(batch) == 1
            actions.append(batch[0]['action'])
            client.post(f"/internal/accounts/{rid}/commands/{batch[0]['id']}/ack",
                        headers=worker, json={'success': True, 'message': 'ok'})
        assert actions == ['pause', 'resume', 'stop', 'restart']


def test_robot_upload_identifies_without_executing():
    import io
    import zipfile
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        z.writestr('MeuBot/package.json', '{"name":"meu-bot-grupos"}')
        z.writestr('MeuBot/index.js',
                   "const {default:makeWASocket}=require('@whiskeysockets/baileys');"
                   "// antilink boasvindas antispam menu figurinha ban marcar")
    with TestClient(app) as client:
        h = admin(client)
        created = client.post('/api/robots/upload', headers=h,
                              files={'file': ('MeuBot.zip', buffer.getvalue(),
                                              'application/zip')})
        assert created.status_code == 200, created.text
        data = created.json()
        assert data['channel'] == 'whatsapp' and data['name'] == 'meu-bot-grupos'
        assert data['config']['profile'] == 'custom'
        assert data['config']['antilink'] is True
        assert data['config']['source_name'] == 'MeuBot.zip'
        assert 'menu' in data['config']['commands']
        assert 'ban' in data['config']['commands']
        assert 'marcar' in data['config']['commands']
        # Arquivo que não é ZIP é recusado.
        assert client.post('/api/robots/upload', headers=h,
                           files={'file': ('x.zip', b'nao e zip',
                                           'application/zip')}).status_code == 422


def test_robot_connect_click_never_ignored_and_restarts_dead_worker():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        rid = robot['id']
        # Worker sem sinal de vida (nunca deu heartbeat): clique reinicia o processo.
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'connect'}).status_code == 200
        # Repetir o clique logo em seguida NÃO é ignorado: substitui o pendente.
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'connect'}).status_code == 200
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'pair', 'phone': '5562999998888'}).status_code == 200
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'pair', 'phone': '5562999998888'}).status_code == 200
        with db() as c:
            rows = c.execute(
                "SELECT action,status FROM account_commands WHERE account_id=? ORDER BY id",
                (rid,)).fetchall()
            epoch = c.execute(
                'SELECT worker_epoch FROM service_accounts WHERE id=?', (rid,)).fetchone()[0]
        pending = [r['action'] for r in rows if r['status'] == 'pending']
        assert pending == ['pair']  # clique novo substitui o pedido anterior (QR x código)
        assert epoch >= 1  # supervisor vai respawnar o worker morto
        commands = client.get(f'/internal/accounts/{rid}/commands', headers=worker).json()
        assert commands[0]['action'] == 'pair'  # o último clique é o que vale


def test_robot_original_menus_commands_and_settings():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        data = client.get('/api/robots').json()
        catalog = {c['profile']: c for c in data['catalog']}
        # Comandos originais de cada base, sem travas e sem menu +18.
        assert 'Menudono' in catalog['akame']['commands']
        assert 'Menuadm' in catalog['akame']['commands']
        assert 'Antilinkgp' in catalog['akame']['commands']
        assert not any('trava' in c.lower() for c in catalog['venom']['commands'])
        assert 'linkgrupo' in catalog['venom']['commands']
        assert catalog['akame']['prefix'] == '.' and catalog['venom']['prefix'] == '!'
        akame = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        venom = client.post('/api/robots', headers=h, json={'profile': 'venom'}).json()
        assert akame['config']['prefix'] == '.' and venom['config']['prefix'] == '!'
        # .antiimg 1 / .setprefix no grupo salvam e o painel reflete.
        client.post(f"/internal/accounts/{akame['id']}/robot-config", headers=worker,
                    json={'settings': {'antiimg': True}, 'prefix': '#'})
        listed = {r['id']: r for r in client.get('/api/robots').json()['robots']}
        assert listed[akame['id']]['config']['settings']['antiimg'] is True
        assert listed[akame['id']]['config']['prefix'] == '#'
        config = client.get(f"/internal/accounts/{akame['id']}/config", headers=worker).json()
        assert config['robot']['profile'] == 'akame'
        assert config['robot']['name'] == 'Akame Bot V10'


def test_robot_connect_status_clear_pending_and_hung_restart():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        rid = robot['id']
        # QR velho na tela some na hora do clique e o status fica claro.
        client.post(f'/internal/accounts/{rid}/heartbeat', headers=worker, json={
            'status': 'qr_required', 'qr': 'data:image/png;base64,AAAA',
            'qr_created': time.time(), 'identity': '', 'detail': 'velho'})
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'pair', 'phone': '5562999998888'}).status_code == 200
        listed = client.get('/api/robots').json()['robots'][0]
        assert listed['status'] == 'starting' and listed['qr'] == ''
        assert 'código' in listed['detail']
        assert listed['pending']['action'] == 'pair' and listed['pending']['age'] <= 2
        # Pedido pendurado há mais de 45s + novo clique = worker reinicia
        # (não fica "Gerando…" para sempre) e o pendente antigo é substituído.
        with db() as c:
            c.execute("UPDATE account_commands SET status='processing',created=? "
                      "WHERE account_id=?", (time.time() - 120, rid))
            epoch_before = c.execute(
                'SELECT worker_epoch FROM service_accounts WHERE id=?', (rid,)).fetchone()[0]
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'connect'}).status_code == 200
        with db() as c:
            epoch_after = c.execute(
                'SELECT worker_epoch FROM service_accounts WHERE id=?', (rid,)).fetchone()[0]
            pending = [r['action'] for r in c.execute(
                "SELECT action FROM account_commands WHERE account_id=? AND status='pending'",
                (rid,))]
        assert epoch_after == epoch_before + 1
        assert pending == ['connect']  # QR cancela o código pendente
        listed = client.get('/api/robots').json()['robots'][0]
        assert listed['pending']['action'] == 'connect'
        assert 'QR Code' in listed['detail']


def test_robot_legacy_custom_akame_profile_prefix_and_group_peer():
    """Regressão do .menu mudo: robô antigo salvo como custom/prefixo ! e
    grupo marcado com ID em outro formato têm que virar Akame/./grupo certo."""
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        rid = robot['id']
        with db() as c:
            c.execute("UPDATE robot_configs SET profile='custom',prefix='!',"
                      "source_name='AkameV10-Ofc.zip',commands='[]' WHERE account_id=?", (rid,))
            c.execute("INSERT INTO marketing_groups(account_id,peer,name,available,updated) "
                      "VALUES(?,?,?,?,?)", (rid, '120363000000000001@g.us', 'Grupo', 1, time.time()))
        listed = client.get('/api/robots').json()['robots'][0]
        assert listed['config']['profile'] == 'akame'
        assert listed['config']['prefix'] == '.'
        assert 'Menudono' in listed['config']['commands']
        # Salvar grupo com sufixo de aparelho casa com o grupo conhecido.
        saved = client.put(f'/api/robots/{rid}/groups', headers=h,
                           json={'peers': ['120363000000000001:12@g.us']}).json()
        assert saved['protected'] == 1
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['robot']['profile'] == 'akame'
        assert config['robot']['prefix'] == '.'
        assert config['robot']['groups'] == ['120363000000000001@g.us']
        groups = client.get(f'/api/robots/{rid}/groups').json()
        assert groups[0]['protected'] is True


def test_robot_terminal_logs_live_and_sanitized():
    """Janela terminal master: ligando/comandos ao vivo, sem segredos."""
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        rid = robot['id']
        assert any('criado na área master' in log['message'] for log in robot['logs'])
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'connect'}).status_code == 200
        # Worker manda linhas do terminal; segredo/código/telefone são ocultados.
        assert client.post(f'/internal/accounts/{rid}/robot-log', headers=worker, json={
            'logs': [
                {'level': 'info', 'message': 'Ligando o robô: restaurando a sessão salva…'},
                {'level': 'cmd', 'message': 'Comando recebido no grupo: .menu'},
                {'level': 'error', 'message': 'token=123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ123456 código ABCD-1234 número 5562999998888 grupo 120363000000000001@g.us'},
            ]}).status_code == 200
        client.post(f'/internal/accounts/{rid}/heartbeat', headers=worker, json={
            'status': 'connected', 'identity': '5562999998888',
            'detail': 'Conta autenticada e disponível: 5562999998888'})
        listed = client.get('/api/robots').json()['robots'][0]
        text = '\n'.join(log['message'] for log in listed['logs'])
        assert 'Ligando o robô' in text and 'Comando recebido no grupo: .menu' in text
        assert 'Conta autenticada' in text
        assert 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' not in text
        assert 'ABCD-1234' not in text and '5562999998888' not in text
        assert '120363000000000001@g.us' not in text
        assert '[token oculto]' in text or '[oculto]' in text


def test_lady_v2_catalog_create_and_upload_recognition():
    import io
    import zipfile
    with TestClient(app) as client:
        h = admin(client)
        catalog = {c['profile']: c for c in client.get('/api/robots').json()['catalog']}
        lady = catalog['lady']
        assert lady['name'] == 'Lady V2' and lady['channel'] == 'whatsapp'
        assert lady['prefix'] == '#'  # prefixo original (confing.json)
        assert 'Menuanime' in lady['commands'] and 'tagall' in lady['commands']
        assert 'gerarcpf' not in lady['commands'] and 'cassino' not in lady['commands']
        created = client.post('/api/robots', headers=h, json={'profile': 'lady'}).json()
        assert created['name'] == 'Lady V2' and created['channel'] == 'whatsapp'
        assert created['config']['profile'] == 'lady' and created['config']['prefix'] == '#'
        # Upload da base ladyv2.zip é reconhecido como Lady (não vira Akame/custom).
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr('ladyv2/confing.json', '{"prefix":"#","nomeBot":"*Lady V2*"}')
            z.writestr('ladyv2/menus/menu.js', 'function menuanime(){} // tagall abrirgp fechagp antilink')
        uploaded = client.post('/api/robots/upload', headers=h,
                               files={'file': ('ladyv2.zip', buffer.getvalue(),
                                               'application/zip')}).json()
        assert uploaded['name'] == 'Lady V2'
        assert uploaded['config']['profile'] == 'lady'
        assert uploaded['config']['prefix'] == '#'


def test_uzumaki_v2_catalog_create_and_upload_recognition():
    import io
    import zipfile
    with TestClient(app) as client:
        h = admin(client)
        catalog = {c['profile']: c for c in client.get('/api/robots').json()['catalog']}
        uzu = catalog['uzumaki']
        assert uzu['name'] == 'Uzumaki V2' and uzu['channel'] == 'whatsapp'
        assert uzu['prefix'] == '!'  # prefixo original (info/infobot.json)
        assert 'Menulogos' in uzu['commands'] and 'tagall' in uzu['commands']
        assert 'gerarcpf' not in uzu['commands'] and 'cassino' not in uzu['commands']
        assert 'nuke' not in uzu['commands']
        created = client.post('/api/robots', headers=h, json={'profile': 'uzumaki'}).json()
        assert created['name'] == 'Uzumaki V2' and created['channel'] == 'whatsapp'
        assert created['config']['profile'] == 'uzumaki' and created['config']['prefix'] == '!'
        # Upload da base UZUMAKI-V2.zip é reconhecido como Uzumaki (não vira Akame/custom).
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr('UZUMAKI-V2/info/infobot.json', '{"prefix":"!","nomeBot":"UZUMAKI-V2"}')
            z.writestr('UZUMAKI-V2/index.js', '// menubrincadeiras menupremium menufig antilink tagall')
        uploaded = client.post('/api/robots/upload', headers=h,
                               files={'file': ('UZUMAKI-V2.zip', buffer.getvalue(),
                                               'application/zip')}).json()
        assert uploaded['name'] == 'Uzumaki V2'
        assert uploaded['config']['profile'] == 'uzumaki'
        assert uploaded['config']['prefix'] == '!'


def test_zapgram_forwarder_config_and_whatsapp_queue():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        token = '123456789:' + 'B' * 35
        zap = client.post('/api/robots', headers=h, json={'profile': 'zapgram', 'token': token}).json()
        assert zap['name'] == 'ZapGram' and zap['channel'] == 'telegram'
        assert zap['config']['prefix'] == '!'
        wa = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        saved = client.put(f"/api/robots/{zap['id']}/config", headers=h, json={'zapgram': {
            'source': '-1001111111111', 'telegram_dests': ['-1002222222222', 'lixo'],
            'whatsapp_account_id': wa['id'],
            'whatsapp_dests': ['120363000000000001@g.us', 'invalido'],
            'keywords': 'novidade, promoção', 'block_keywords': ['teste'],
            'block_links': True, 'header': 'Topo', 'footer': 'Rodapé'}})
        assert saved.status_code == 200, saved.text
        cfg = saved.json()['config']['settings']['zapgram']
        assert cfg['telegram_dests'] == ['-1002222222222']
        assert cfg['whatsapp_dests'] == ['120363000000000001@g.us']
        assert cfg['keywords'] == ['novidade', 'promoção'] and cfg['header'] == 'Topo'
        # Worker do Telegram enfileira pro WhatsApp do robô escolhido.
        result = client.post(f"/internal/accounts/{zap['id']}/zapgram-forward",
                             headers=worker, json={'text': 'Mensagem encaminhada'}).json()
        assert result == {'ok': True, 'queued': 1}
        rows = client.get(f"/internal/accounts/{wa['id']}/outbox", headers=worker).json()
        assert len(rows) == 1 and rows[0]['peer'] == '120363000000000001@g.us'
        assert rows[0]['payload']['text'] == 'Mensagem encaminhada'
        # Conta de WhatsApp inválida é recusada.
        bad = client.put(f"/api/robots/{zap['id']}/config", headers=h,
                         json={'zapgram': {'whatsapp_account_id': zap['id']}})
        assert bad.status_code == 422


def test_sakura_catalog_create_and_upload_recognition():
    import io
    import zipfile
    with TestClient(app) as client:
        h = admin(client)
        catalog = {c['profile']: c for c in client.get('/api/robots').json()['catalog']}
        sak = catalog['sakura']
        assert sak['name'] == 'Sakura Bot' and sak['channel'] == 'whatsapp'
        assert sak['prefix'] == '.'  # prefixo original (arquivo/settings/setting.json)
        assert 'modobrincadeira' in sak['commands'] and 'linkgp2' in sak['commands']
        assert 'seradm' not in sak['commands'] and 'vidporno' not in sak['commands']
        assert 'console' not in sak['commands']
        created = client.post('/api/robots', headers=h, json={'profile': 'sakura'}).json()
        assert created['name'] == 'Sakura Bot' and created['channel'] == 'whatsapp'
        assert created['config']['profile'] == 'sakura' and created['config']['prefix'] == '.'
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr('SAKURA-BOT/arquivo/settings/setting.json', '{"prefix":".","nomeBot":"SAKURA BOT"}')
            z.writestr('SAKURA-BOT/index.js', '// modobrincadeira linkgp2 ativargp antilink')
        uploaded = client.post('/api/robots/upload', headers=h,
                               files={'file': ('SAKURA-BOT.zip', buffer.getvalue(),
                                               'application/zip')}).json()
        assert uploaded['name'] == 'Sakura Bot'
        assert uploaded['config']['profile'] == 'sakura'
        assert uploaded['config']['prefix'] == '.'


def test_robot_switch_profile_keeps_whatsapp_session_and_groups():
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'uzumaki'}).json()
        rid = robot['id']
        # Número conectado e grupo marcado, como no uso real do dono.
        client.post(f'/internal/accounts/{rid}/heartbeat', headers=worker, json={
            'status': 'connected', 'identity': '5562999998888@c.us', 'detail': ''})
        client.post(f'/internal/accounts/{rid}/groups', headers=worker, json={
            'full': True, 'items': [
                {'peer': '120363000000000001@g.us', 'name': 'SHELBY - ATUALIZAÇÕES', 'available': True}]})
        client.put(f'/api/robots/{rid}/groups', headers=h,
                   json={'peers': ['120363000000000001@g.us']})
        client.put(f'/api/robots/{rid}/config', headers=h, json={
            'owner_name': 'Káryston', 'owner_number': '5562999998888',
            'authorized_admins': [{'name': 'Cliente', 'number': '5562988887777'}]})
        # Trocar para a Sakura no mesmo número: sem desconectar.
        switched = client.post(f'/api/robots/{rid}/switch', headers=h,
                               json={'profile': 'sakura'}).json()
        assert switched['id'] == rid and switched['name'] == 'Sakura Bot'
        assert switched['status'] == 'connected'
        assert switched['identity'] == '5562999998888@c.us'
        assert switched['groups_protected'] == 1
        assert switched['config']['profile'] == 'sakura'
        assert switched['config']['prefix'] == '.'  # prefixo original da Sakura
        assert switched['config']['owner_name'] == 'Káryston'
        assert switched['config']['authorized_admins'][0]['number'] == '5562988887777'
        assert 'modobrincadeira' in switched['config']['commands']
        # O worker relê a configuração e já responde como Sakura, mesmos grupos.
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['robot']['profile'] == 'sakura'
        assert config['robot']['groups'] == ['120363000000000001@g.us']
        # Nenhuma conta nova foi criada e nenhum comando de conexão saiu.
        assert len(client.get('/api/robots').json()['robots']) == 1
        with db() as c:
            assert c.execute(
                "SELECT count(*) FROM account_commands WHERE account_id=? "
                "AND action IN ('connect','pair','disconnect','reset')",
                (rid,)).fetchone()[0] == 0
        # ZapGram (Telegram) não entra na troca; robô de Telegram também não troca.
        assert client.post(f'/api/robots/{rid}/switch', headers=h,
                           json={'profile': 'zapgram'}).status_code == 422
        zap = client.post('/api/robots', headers=h, json={
            'profile': 'zapgram', 'token': '123456789:AAEexemploDeTokenParaTeste1234567890'}).json()
        assert client.post(f"/api/robots/{zap['id']}/switch", headers=h,
                           json={'profile': 'sakura'}).status_code == 409


def test_aleatory_takeshi_catalog_create_and_upload_recognition():
    import io
    import zipfile
    with TestClient(app) as client:
        h = admin(client)
        catalog = {c['profile']: c for c in client.get('/api/robots').json()['catalog']}
        assert [c['profile'] for c in client.get('/api/robots').json()['catalog']] == [
            'akame', 'venom', 'lady', 'uzumaki', 'sakura', 'sakura_v6', 'aleatory', 'takeshi', 'consultas', 'consultas_telegram', 'zapgram']
        ale = catalog['aleatory']
        assert ale['name'] == 'Aleatory Bot' and ale['channel'] == 'whatsapp'
        assert ale['prefix'] == '!'  # prefixo original (dono/settings.json)
        assert 'efeitosimg' in ale['commands'] and 'infocontador' in ale['commands']
        assert 'transmitir' not in ale['commands'] and 'gerarcpf' not in ale['commands']
        assert 'cassino' not in ale['commands']
        tak = catalog['takeshi']
        assert tak['name'] == 'Takeshi Bot' and tak['channel'] == 'whatsapp'
        assert tak['prefix'] == '/'  # prefixo original (src/config.js)
        assert 'menuadmin' in tak['commands'] and 'antilottiesticker' in tak['commands']
        assert 'exec' not in tak['commands'] and 'cep' not in tak['commands']
        created = client.post('/api/robots', headers=h, json={'profile': 'takeshi'}).json()
        assert created['name'] == 'Takeshi Bot'
        assert created['config']['profile'] == 'takeshi' and created['config']['prefix'] == '/'
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr('aleatory/menus/menu.js', '// efeitosimg menupremium infocontador antilink')
        uploaded = client.post('/api/robots/upload', headers=h,
                               files={'file': ('aleatory.zip', buffer.getvalue(),
                                               'application/zip')}).json()
        assert uploaded['name'] == 'Aleatory Bot'
        assert uploaded['config']['profile'] == 'aleatory'
        assert uploaded['config']['prefix'] == '!'


def test_sakura_v6_catalog_create_switch_upload_and_delete_robot():
    import io
    import zipfile
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        data = client.get('/api/robots').json()
        catalog = {c['profile']: c for c in data['catalog']}
        assert [c['profile'] for c in data['catalog']] == [
            'akame', 'venom', 'lady', 'uzumaki', 'sakura', 'sakura_v6',
            'aleatory', 'takeshi', 'consultas', 'consultas_telegram', 'zapgram']
        v6 = catalog['sakura_v6']
        assert v6['name'] == 'Sakura Bot V6' and v6['channel'] == 'whatsapp'
        assert v6['prefix'] == '!'  # prefixo original (dono/settings.json V6.9.5)
        assert len(v6['commands']) >= 400
        for cmd in ('menu', 'menuadm', 'menulider', 'menuplay', 'figurinhas',
                    'menulogos', 'menuvip', 'infomestre', 'falar', 'sakura',
                    'antilink', 'playvoz', 'divug'):
            assert cmd in v6['commands']
        for forbidden in ('seradm', 'transmitir', 'puxadados', 'gerarcpf',
                          'cassino', 'pornhub', 'hentai', 'banghost'):
            assert forbidden not in v6['commands']
        # A Sakura atual continua intacta, separada da original V6.
        assert catalog['sakura']['name'] == 'Sakura Bot'
        assert catalog['sakura']['prefix'] == '.'
        created = client.post('/api/robots', headers=h,
                              json={'profile': 'sakura_v6'}).json()
        assert created['name'] == 'Sakura Bot V6'
        assert created['config']['profile'] == 'sakura_v6'
        assert created['config']['prefix'] == '!'
        # !divug: só o dono divulga; o texto oficial salva por grupo
        # e sobrevive ao deploy pelo settings do robô. Sem liberação
        # para membros nem pedido/aprovação (divug_on/pend limpos).
        group = '120363000000000001'
        client.post(f"/internal/accounts/{created['id']}/robot-config",
                    headers=worker, json={'settings': {
                        f'divug_text_{group}': 'Grupo novo, entra aí!',
                        f'divug_on_{group}': False,
                        f'divug_pend_{group}': ''}})
        listed = {r['id']: r for r in client.get('/api/robots').json()['robots']}
        saved_settings = listed[created['id']]['config']['settings']
        assert saved_settings[f'divug_text_{group}'] == 'Grupo novo, entra aí!'
        assert saved_settings[f'divug_on_{group}'] is False
        assert saved_settings[f'divug_pend_{group}'] == ''
        # Troca sem desconectar para a V6 no mesmo número.
        other = client.post('/api/robots', headers=h,
                            json={'profile': 'sakura'}).json()
        client.post(f"/internal/accounts/{other['id']}/heartbeat", headers=worker,
                    json={'status': 'connected', 'identity': '5562999998888@c.us',
                          'detail': ''})
        switched = client.post(f"/api/robots/{other['id']}/switch", headers=h,
                               json={'profile': 'sakura_v6'}).json()
        assert switched['id'] == other['id']
        assert switched['name'] == 'Sakura Bot V6'
        assert switched['status'] == 'connected'
        assert switched['config']['profile'] == 'sakura_v6'
        assert switched['config']['prefix'] == '!'
        # Upload da base original é reconhecido como V6, não como a atual.
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr('sakura-botv6.9.5/dono/settings.json',
                       '{"prefix":"!","nomeBot":"SAKURA-BOT V6.9.5"}')
            z.writestr('sakura-botv6.9.5/menus/menu.js',
                       '// Scheyot menulider menuplay infomestre figurinhas falar sakura')
        uploaded = client.post('/api/robots/upload', headers=h,
                               files={'file': ('sakura-botv6.9.5.zip',
                                               buffer.getvalue(),
                                               'application/zip')}).json()
        assert uploaded['name'] == 'Sakura Bot V6'
        assert uploaded['config']['profile'] == 'sakura_v6'
        assert uploaded['config']['prefix'] == '!'
        # Gerenciar/deletar: nome errado não apaga; online não apaga.
        wrong = client.post(f"/api/robots/{created['id']}/delete", headers=h,
                            json={'confirm_name': 'outro nome'})
        assert wrong.status_code == 422
        online = client.post(f"/api/robots/{other['id']}/delete", headers=h,
                             json={'confirm_name': 'Sakura Bot V6'})
        assert online.status_code == 409
        # ZapGram usando este robô como envio bloqueia a exclusão.
        zap = client.post('/api/robots', headers=h, json={
            'profile': 'zapgram',
            'token': '123456789:AAEexemploDeTokenParaTeste1234567890'}).json()
        client.put(f"/api/robots/{zap['id']}/config", headers=h,
                   json={'zapgram': {'whatsapp_account_id': created['id']}})
        blocked = client.post(f"/api/robots/{created['id']}/delete", headers=h,
                              json={'confirm_name': 'Sakura Bot V6'})
        assert blocked.status_code == 409
        client.put(f"/api/robots/{zap['id']}/config", headers=h,
                   json={'zapgram': {'whatsapp_account_id': 0}})
        # Agora apaga só o robô salvo; catálogo e os outros continuam.
        deleted = client.post(f"/api/robots/{created['id']}/delete", headers=h,
                              json={'confirm_name': 'sakura bot v6'})
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()['ok'] is True
        after = client.get('/api/robots').json()
        assert len(after['catalog']) == 11
        ids = [r['id'] for r in after['robots']]
        assert created['id'] not in ids
        assert other['id'] in ids and uploaded['id'] in ids and zap['id'] in ids


def test_robot_ai_shared_engine_limits_and_media(monkeypatch):
    """IA compartilhada dos robôs: reusa Assistente IA, com limite diário,
    dono sem cota, aviso claro desligada e transcrição só com Gemini."""
    from app import support_ai
    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'takeshi'}).json()
        rid = robot['id']
        client.put(f'/api/robots/{rid}/config', headers=h,
                   json={'owner_number': '5562999998888'})
        url = f'/internal/accounts/{rid}/robot-ai'
        # IA desligada/sem chave: aviso claro, sem fingir resposta.
        off = client.post(url, headers=worker, json={
            'task': 'ask', 'text': 'oi', 'group': 'g1', 'sender': '5562000000002'}).json()
        assert off['ok'] is False and off['code'] == 'ai-off'
        assert 'Assistente IA' in off['text']
        # Sem token do worker: negado.
        assert client.post(url, json={'task': 'ask', 'text': 'oi'}).status_code in (401, 403)
        # IA ligada (provedor simulado): responde; limite por usuário vale.
        monkeypatch.setattr(support_ai, 'enabled', lambda c: True)
        monkeypatch.setattr(support_ai, 'call_model',
                            lambda c, messages: 'resposta simulada')
        with db() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES('robot_ai_user_daily_limit','1')")
        first = client.post(url, headers=worker, json={
            'task': 'ask', 'text': 'oi', 'group': 'g1', 'sender': '5562000000002'}).json()
        assert first == {'ok': True, 'code': 'ok', 'text': 'resposta simulada'}
        second = client.post(url, headers=worker, json={
            'task': 'ask', 'text': 'oi de novo', 'group': 'g1',
            'sender': '5562000000002'}).json()
        assert second['ok'] is False and second['code'] == 'limit'
        # Dono não consome cota e continua testando.
        owner = client.post(url, headers=worker, json={
            'task': 'ask', 'text': 'teste do dono', 'group': 'g1',
            'sender': '5562999998888'}).json()
        assert owner['ok'] is True
        # Transcrição com provedor não-Gemini: aviso claro para trocar.
        monkeypatch.setattr(support_ai, 'provider', lambda c: 'openai')
        import base64
        media = client.post(url, headers=worker, json={
            'task': 'transcribe', 'text': '', 'group': 'g1',
            'sender': '5562999998888', 'media_mime': 'audio/ogg',
            'media_b64': base64.b64encode(b'audio').decode()}).json()
        assert media['ok'] is False and media['code'] == 'ai-provider'
        assert 'Gemini' in media['text']


def test_robot_maintenance_files_backup_restore_and_safe_export():
    import io
    import zipfile

    with TestClient(app) as client:
        h = admin(client)
        worker = {'Authorization': 'Bearer ' + WORKER_TOKEN}
        robot = client.post('/api/robots', headers=h, json={'profile': 'akame'}).json()
        rid = robot['id']
        # Manutenção: conectado, sem responder; worker recebe pausado.
        assert client.post(f'/api/robots/{rid}/action', headers=h,
                           json={'action': 'maintenance'}).status_code == 200
        listed = client.get('/api/robots').json()['robots'][0]
        assert listed['status'] == 'maintenance'
        assert listed['config']['state'] == 'maintenance'
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['robot']['state'] == 'paused'
        assert config['robot']['maintenance'] is True
        commands = client.get(f'/internal/accounts/{rid}/commands', headers=worker).json()
        assert commands[0]['action'] == 'pause'
        # Voltar a ligar.
        client.post(f'/api/robots/{rid}/action', headers=h, json={'action': 'resume'})
        config = client.get(f'/internal/accounts/{rid}/config', headers=worker).json()
        assert config['robot']['state'] == 'running'
        # Arquivos permitidos, busca e somente leitura dos comandos originais.
        files = client.get(f'/api/robots/{rid}/files').json()['files']
        assert [f['key'] for f in files] == ['boas-vindas', 'despedida', 'regras',
                                             'respostas', 'menu-extra',
                                             'configuracao', 'comandos']
        found = client.get(f'/api/robots/{rid}/files', params={'q': 'boas-vindas.txt'}).json()['files']
        assert [f['key'] for f in found] == ['boas-vindas']
        assert client.put(f'/api/robots/{rid}/files/comandos', headers=h,
                          json={'content': 'x'}).status_code == 403
        assert client.get(f'/api/robots/{rid}/files/segredo').status_code == 404
        # Salvar cria backup; segredo colado é ocultado; restaurar volta.
        client.put(f'/api/robots/{rid}/files/boas-vindas', headers=h,
                   json={'content': 'Bem-vindo ao grupo!'})
        saved = client.put(f'/api/robots/{rid}/files/boas-vindas', headers=h,
                           json={'content': 'Olá!\ntoken: abc123456789'}).json()
        assert 'abc123456789' not in saved['content']
        detail = client.get(f'/api/robots/{rid}/files/boas-vindas').json()
        assert len(detail['versions']) == 2
        oldest = detail['versions'][-1]
        restored = client.post(
            f"/api/robots/{rid}/files/boas-vindas/restore/{oldest['id']}",
            headers=h, json={}).json()
        assert restored['content'] == ''
        # Exportar ZIP seguro, sem token/sessão/credencial.
        exported = client.get(f'/api/robots/{rid}/export', headers=h)
        assert exported.status_code == 200
        assert exported.headers['content-type'].startswith('application/zip')
        with zipfile.ZipFile(io.BytesIO(exported.content)) as zf:
            names = zf.namelist()
            assert 'identificacao.json' in names
            assert 'boas-vindas.txt' in names
            assert 'comandos-originais.txt' in names
            blob = b'\n'.join(zf.read(name) for name in names).decode()
        assert 'abc123456789' not in blob
        assert 'token:' not in blob.lower().replace('sem token', '')
