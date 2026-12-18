"""Marketing: destino Contatos, Grupos ou Ambos + proteções reforçadas de grupo."""
import time
from contextlib import contextmanager
from fastapi.testclient import TestClient
from app.main import app
from app.db import db
from app.security import hash_password, encrypt
from app.campaign_delivery import claim, GROUP_INTERVAL_MIN, GROUP_DAILY_LIMIT

@contextmanager
def client():
    with db() as c:
        c.execute('INSERT OR IGNORE INTO admins(email,password) VALUES("test@example.com",?)',
                  (hash_password('campaign-test-password'),))
    with TestClient(app) as x:
        x.post('/auth/login', headers={'Origin': 'http://testserver'},
               json={'email': 'test@example.com', 'password': 'campaign-test-password'})
        x.headers.update({'Origin': 'http://testserver',
                          'X-CSRF-Token': x.get('/api/session').json()['csrf']})
        yield x

def seed(people=2):
    with db() as c:
        acc = c.execute(
            'INSERT INTO service_accounts(name,channel,purpose,marketing,status,updated,token) '
            'VALUES("Marketing","telegram","marketing",1,"connected",?,?)',
            (time.time(), encrypt('123456:abcdefghijklmnopqrstuvwx'))).lastrowid
        for n in range(people):
            cid = c.execute('INSERT INTO customers(name,phone) VALUES(?,?)',
                            ('Cliente ' + str(n), '55119999' + str(n))).lastrowid
            c.execute('INSERT INTO identities VALUES("telegram",?,?)',
                      ('conn:' + str(acc) + ':' + str(100 + n), cid))
            c.execute('INSERT INTO marketing_consents VALUES(?,'
                      '"telegram","opted_in","Autorização expressa em chat",?)',
                      (cid, time.time()))
        campaign = c.execute(
            'INSERT INTO marketing_campaigns(title,channel,audience,content,created,updated) '
            'VALUES("Oferta","telegram","all","Novidades Shelby",?,?)',
            (time.time(), time.time())).lastrowid
    return acc, campaign

def add_group(acc, peer, name, authorized=1, available=1):
    with db() as c:
        return c.execute(
            'INSERT INTO marketing_groups(account_id,peer,name,available,authorized,source,updated) '
            'VALUES(?,?,?,?,?,?,?)',
            (acc, peer, name, available, authorized,
             'Administrador autorizou' if authorized else '', time.time())).lastrowid

def policy(acc, **kw):
    if kw.get('target', 'people') != 'groups' and 'contacts' not in kw:
        with db() as c:
            kw['contacts'] = [r[0] for r in c.execute(
                'SELECT customer_id FROM marketing_consents WHERE status="opted_in" ORDER BY customer_id')]
    return {'account_id': acc, 'interval': 60, 'daily_limit': 100, 'hour_start': 0,
            'hour_end': 24, 'weekdays': list(range(7)), 'confirmed': True, **kw}

def test_both_contacts_and_selected_groups_only():
    acc, cid = seed(people=2)
    g1 = add_group(acc, '-100100100', 'Grupo escolhido')
    add_group(acc, '-100200200', 'Grupo não escolhido')
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/audience',
                   json=policy(acc, target='both', groups=[g1]))
        assert r.status_code == 200, r.text
        assert r.json()['people'] == 2 and r.json()['groups'] == 1
        assert r.json()['group_protections']['daily_limit'] == GROUP_DAILY_LIMIT
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                   json=policy(acc, target='both', groups=[g1]))
        assert r.status_code == 200, r.text
        assert r.json()['recipients'] == 3 and r.json()['groups'] == 1
    with db() as c:
        peers = {row[0] for row in c.execute('SELECT peer FROM marketing_deliveries')}
        assert peers == {'100', '101', '-100100100'}  # grupo não escolhido fica fora
        run = c.execute('SELECT * FROM campaign_runs').fetchone()
        # Com grupos, proteções são obrigatórias mesmo sem marcar na tela.
        assert run['humanize'] and run['warmup'] and run['optout_guard']

def test_groups_require_manual_selection_and_authorization():
    acc, cid = seed(people=0)
    g_off = add_group(acc, '-100300300', 'Sem autorização', authorized=0)
    with client() as x:
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                      json=policy(acc, target='groups', groups=[])).status_code == 422
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                   json=policy(acc, target='groups', groups=[g_off]))
        assert r.status_code == 409 and 'autorização' in r.json()['detail']

def test_group_pace_floor_and_optout_footer():
    acc, cid = seed(people=0)
    g1 = add_group(acc, '-100100100', 'Grupo 1')
    g2 = add_group(acc, '-100200200', 'Grupo 2')
    with client() as x:
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                      json=policy(acc, target='groups', groups=[g1, g2],
                                  interval=30)).status_code == 200
    now = time.time()
    with db() as c:
        run = c.execute('SELECT group_interval FROM campaign_runs').fetchone()
        assert run[0] >= GROUP_INTERVAL_MIN  # ritmo de grupo tem piso humano de 10 min
        c.execute('BEGIN IMMEDIATE')
        job = claim(c, acc, now)
        assert job and 'SAIR' in job['payload']['text']  # rodapé de saída no grupo
        clock = c.execute('SELECT next_at FROM marketing_account_clock WHERE account_id=?',
                          (acc,)).fetchone()[0]
        assert clock >= now + GROUP_INTERVAL_MIN
        assert claim(c, acc, now + 120) is None  # 2 min depois ainda não sai outro grupo

def test_group_cooldown_and_suppression_block_resend():
    acc, cid = seed(people=0)
    g1 = add_group(acc, '-100100100', 'Grupo recente')
    with db() as c:
        old = c.execute(
            'INSERT INTO marketing_campaigns(title,channel,audience,content,created,updated) '
            'VALUES("Anterior","telegram","all","Oi",?,?)', (time.time(), time.time())).lastrowid
        c.execute('INSERT INTO marketing_deliveries(campaign_id,account_id,peer,group_id,status,sent) '
                  'VALUES(?,?,?,?,?,?)', (old, acc, '-100100100', g1, 'sent', time.time() - 3600))
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/audience',
                   json=policy(acc, target='groups', groups=[g1]))
        assert r.json()['groups'] == 0 and '72h' in r.json()['problems'][0]
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                      json=policy(acc, target='groups', groups=[g1])).status_code == 409
    # Grupo que enviou SAIR fica descadastrado e não recebe de novo.
    with db() as c:
        c.execute('DELETE FROM marketing_deliveries')
        c.execute('INSERT INTO marketing_suppressions VALUES("telegram","-100100100",?)',
                  (time.time(),))
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                   json=policy(acc, target='groups', groups=[g1]))
        assert r.status_code == 409 and 'SAIR' in r.json()['detail']

def test_group_daily_cap_waits_but_contacts_continue():
    acc, cid = seed(people=1)
    groups = [add_group(acc, f'-10010010{i}', f'Grupo {i}') for i in range(3)]
    with client() as x:
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                      json=policy(acc, target='both', groups=groups)).status_code == 200
    now = time.time()
    with db() as c:
        # Simula o teto de grupos do dia já atingido por outra campanha.
        old = c.execute(
            'INSERT INTO marketing_campaigns(title,channel,audience,content,created,updated) '
            'VALUES("Anterior","telegram","all","Oi",?,?)', (time.time(), time.time())).lastrowid
        for i in range(GROUP_DAILY_LIMIT):
            c.execute('INSERT INTO marketing_deliveries(campaign_id,account_id,peer,group_id,status,started,sent) '
                      'VALUES(?,?,?,?,?,?,?)',
                      (old, acc, f'-10090090{i}', None, 'sent', now, now))
            c.execute('UPDATE marketing_deliveries SET group_id=? WHERE peer=?',
                      (groups[0], f'-10090090{i}'))
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        job = claim(c, acc, now)
        assert job and job['peer'] == '100'  # contato sai; grupos esperam amanhã
        c.execute("UPDATE marketing_deliveries SET status='sent',sent=? WHERE id=?",
                  (now, job['id']))
        c.execute('UPDATE marketing_account_clock SET next_at=0')
        c.execute('UPDATE campaign_runs SET next_at=0')
        assert claim(c, acc, now + 10) is None  # só restam grupos, teto atingido
        pending = c.execute("SELECT count(*) FROM marketing_deliveries "
                            "WHERE campaign_id=? AND status='pending'", (cid,)).fetchone()[0]
        assert pending == 3  # grupos não são descartados, ficam para o próximo dia
