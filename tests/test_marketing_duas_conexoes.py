"""Duas conexões: exclusiva de Marketing x Atendimento + Marketing moderado.

O modo moderado (purpose='both', o número principal que também atende)
tem limites bem mais baixos, travados no servidor mesmo se a tela pedir
mais rápido/maior. A exclusiva mantém os limites atuais e a conexão só
de atendimento continua recusada. Mesma pessoa/grupo não recebe
duplicado pelas duas conexões (cooldown de 72h compartilhado).
"""
import time
from contextlib import contextmanager
from fastapi.testclient import TestClient
from app.main import app
from app.db import db
from app.security import hash_password
from app.campaign_delivery import claim, group_problem, mode_limits, warmup_limit


@contextmanager
def client():
    with db() as c:
        c.execute('INSERT INTO admins(email,password) VALUES("test@example.com",?)',
                  (hash_password('duas-conexoes-test-password'),))
    with TestClient(app) as x:
        x.post('/auth/login', headers={'Origin': 'http://testserver'},
               json={'email': 'test@example.com', 'password': 'duas-conexoes-test-password'})
        x.headers.update({'Origin': 'http://testserver',
                          'X-CSRF-Token': x.get('/api/session').json()['csrf']})
        yield x


def seed():
    """Exclusiva + moderado (também atende) + só atendimento, mesmo canal."""
    now = time.time()
    with db() as c:
        ids = {}
        for key, name, purpose, attendance, marketing in (
                ('exclusive', 'WhatsApp Marketing', 'marketing', 0, 1),
                ('moderate', 'WhatsApp Principal', 'both', 1, 1),
                ('attendance', 'WhatsApp Atendimento', 'attendance', 1, 0)):
            ids[key] = c.execute(
                'INSERT INTO service_accounts(name,channel,purpose,attendance,marketing,status,updated)'
                ' VALUES(?,?,?,?,?,"connected",?)',
                (name, 'whatsapp', purpose, attendance, marketing, now)).lastrowid
        customers = []
        for n in range(3):
            cid = c.execute('INSERT INTO customers(name,phone) VALUES(?,?)',
                            ('Cliente ' + str(n), '55119999000' + str(n))).lastrowid
            customers.append(cid)
            # A mesma pessoa existe nas duas conexões de marketing.
            for key in ('exclusive', 'moderate'):
                c.execute('INSERT INTO identities VALUES("whatsapp",?,?)',
                          ('conn:%s:55119999000%s@c.us' % (ids[key], n), cid))
            c.execute('INSERT INTO marketing_consents VALUES(?,"whatsapp","opted_in","Autorização expressa",?)',
                      (cid, now))
        # O mesmo grupo existe como uma linha por conexão, com o mesmo peer.
        groups = {}
        for key in ('exclusive', 'moderate'):
            groups[key] = c.execute(
                'INSERT INTO marketing_groups(account_id,peer,name,available,authorized,source,updated)'
                ' VALUES(?,"120363000000000001@g.us","Grupo VIP",1,1,"Administrador autorizou",?)',
                (ids[key], now)).lastrowid
    return ids, customers, groups


def campaign():
    with db() as c:
        return c.execute(
            'INSERT INTO marketing_campaigns(title,channel,audience,content,created,updated)'
            ' VALUES("Oferta","whatsapp","all","Novidades Shelby",?,?)',
            (time.time(), time.time())).lastrowid


def body(account_id, customers, **kw):
    base = {'account_id': account_id, 'target': 'people', 'contacts': customers,
            'hour_start': 0, 'hour_end': 24, 'weekdays': list(range(7)), 'confirmed': True}
    base.update(kw)
    return base


def test_moderate_schedule_clamps_everything_server_side():
    ids, customers, _ = seed()
    cid = campaign()
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/schedule', json=body(
            ids['moderate'], customers, people_interval_minutes=1, group_interval_minutes=1,
            daily_limit=500, pause_every=50, pause_minutes=1))
        assert r.status_code == 200, r.text
        data = r.json()
        assert data['mode'] == 'moderado'
        assert data['interval'] == 600        # mínimo 10 min entre contatos
        assert data['group_interval'] == 1800  # mínimo 30 min entre grupos
        assert data['daily_limit'] == 30       # teto duro do dia
        assert data['pause_every'] == 5        # pausa longa a cada 5 no máximo
        assert data['pause_minutes'] == 30     # pausa de no mínimo 30 min
    with db() as c:
        run = c.execute('SELECT interval,group_interval,daily_limit,pause_every,pause_minutes'
                        ' FROM campaign_runs WHERE campaign_id=?', (cid,)).fetchone()
        assert tuple(run) == (600, 1800, 30, 5, 30)


def test_moderate_defaults_are_slower_than_exclusive():
    ids, customers, _ = seed()
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{campaign()}/schedule',
                   json=body(ids['moderate'], customers))
        assert r.status_code == 200, r.text
        data = r.json()
        assert (data['interval'], data['group_interval'], data['daily_limit']) == (900, 2700, 30)


def test_exclusive_keeps_current_limits():
    ids, customers, _ = seed()
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{campaign()}/schedule', json=body(
            ids['exclusive'], customers, people_interval_minutes=1, group_interval_minutes=1,
            daily_limit=500, pause_every=50, pause_minutes=1))
        assert r.status_code == 200, r.text
        data = r.json()
        assert data['mode'] == 'exclusivo'
        assert (data['interval'], data['group_interval'], data['daily_limit'],
                data['pause_every'], data['pause_minutes']) == (180, 600, 500, 50, 10)
        r = x.post(f'/api/ui/marketing/campaigns/{campaign()}/schedule',
                   json=body(ids['exclusive'], customers))
        data = r.json()
        assert (data['interval'], data['group_interval'], data['daily_limit']) == (300, 900, 100)


def test_attendance_only_is_still_refused_everywhere():
    ids, customers, _ = seed()
    cid = campaign()
    with client() as x:
        assert x.get('/api/ui/marketing/contacts',
                     params={'account_id': ids['attendance']}).status_code == 409
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/audience',
                      json=body(ids['attendance'], customers)).status_code == 409
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                      json=body(ids['attendance'], customers)).status_code == 409


def test_preview_reports_mode_limits():
    ids, customers, _ = seed()
    cid = campaign()
    with client() as x:
        data = x.post(f'/api/ui/marketing/campaigns/{cid}/audience',
                      json=body(ids['moderate'], customers)).json()
        assert data['mode'] == 'moderado'
        assert data['limits']['daily_limit'] == 30
        assert data['people_interval_min'] == 600
        assert data['group_protections'] == {'interval_min': 1800, 'interval_default': 2700,
                                             'daily_limit': 3, 'cooldown_hours': 72}
        data = x.post(f'/api/ui/marketing/campaigns/{cid}/audience',
                      json=body(ids['exclusive'], customers)).json()
        assert data['mode'] == 'exclusivo' and data['people_interval_min'] == 180


def test_warmup_and_limits_units():
    now = time.time()
    moderate = {'purpose': 'both', 'marketing_since': now}
    exclusive = {'purpose': 'marketing', 'marketing_since': now}
    assert warmup_limit(moderate, now) == 10
    assert warmup_limit({**moderate, 'marketing_since': now - 2 * 86400}, now) == 20
    assert warmup_limit({**moderate, 'marketing_since': now - 30 * 86400}, now) == 30
    assert warmup_limit(exclusive, now) == 20
    assert warmup_limit({**exclusive, 'marketing_since': now - 2 * 86400}, now) == 50
    assert mode_limits(moderate)['group_daily_limit'] == 3
    assert mode_limits(exclusive)['group_daily_limit'] == 10


def test_claim_enforces_moderate_even_if_run_stored_fast():
    ids, customers, _ = seed()
    cid = campaign()
    with client() as x:
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                      json=body(ids['moderate'], customers)).status_code == 200
    now = time.time()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        # Simula campanha antiga/gravada rápida: o claim trava de novo.
        c.execute('UPDATE campaign_runs SET interval=60,group_interval=60,daily_limit=500,'
                  'pause_every=50,pause_minutes=1 WHERE campaign_id=?', (cid,))
        c.execute('UPDATE service_accounts SET updated=?,marketing_since=? WHERE id=?',
                  (now, now - 30 * 86400, ids['moderate']))
        job = claim(c, ids['moderate'], now)
        assert job
        next_at = c.execute('SELECT next_at FROM campaign_runs WHERE campaign_id=?',
                            (cid,)).fetchone()[0]
        assert next_at - now >= 600  # piso moderado de 10 min, nunca 1 min


def test_claim_moderate_daily_cap_despite_stored_limit():
    ids, customers, _ = seed()
    cid = campaign()
    with client() as x:
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                      json=body(ids['moderate'], customers)).status_code == 200
    now = time.time()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('UPDATE campaign_runs SET daily_limit=500 WHERE campaign_id=?', (cid,))
        c.execute('UPDATE service_accounts SET updated=?,marketing_since=? WHERE id=?',
                  (now, now - 30 * 86400, ids['moderate']))
        for n in range(30):  # já usou o teto moderado do dia
            c.execute('INSERT INTO marketing_deliveries(campaign_id,account_id,peer,status,started,sent)'
                      ' VALUES(?,?,?,"sent",?,?)', (cid, ids['moderate'], 'usado%s@c.us' % n, now, now))
        assert claim(c, ids['moderate'], now) is None


def test_same_person_not_duplicated_across_connections():
    ids, customers, _ = seed()
    first = campaign()
    with db() as c:
        c.execute('INSERT INTO marketing_deliveries(campaign_id,account_id,peer,customer_id,status,sent)'
                  ' VALUES(?,?,?,?,"sent",?)',
                  (first, ids['exclusive'], '551199990000@c.us', customers[0], time.time()))
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{campaign()}/schedule',
                   json=body(ids['moderate'], [customers[0]]))
        assert r.status_code == 409 and '72h' in r.text


def test_same_group_not_duplicated_across_connections():
    ids, _, groups = seed()
    first = campaign()
    with db() as c:
        c.execute('INSERT INTO marketing_deliveries(campaign_id,account_id,peer,group_id,status,sent)'
                  ' VALUES(?,?,?,?,"sent",?)',
                  (first, ids['exclusive'], '120363000000000001@g.us', groups['exclusive'], time.time()))
        acc = dict(c.execute('SELECT * FROM service_accounts WHERE id=?', (ids['moderate'],)).fetchone())
        row = c.execute('SELECT * FROM marketing_groups WHERE id=?', (groups['moderate'],)).fetchone()
        assert '72h' in group_problem(c, acc, row)
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{campaign()}/schedule', json=body(
            ids['moderate'], [], target='groups', groups=[groups['moderate']]))
        assert r.status_code == 409 and '72h' in r.text


def test_group_sending_on_other_connection_waits_instead_of_duplicating():
    ids, _, groups = seed()
    cid = campaign()
    with client() as x:
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule', json=body(
            ids['moderate'], [], target='groups', groups=[groups['moderate']])).status_code == 200
    now = time.time()
    other = campaign()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('UPDATE service_accounts SET updated=? WHERE id=?', (now, ids['moderate']))
        c.execute('INSERT INTO marketing_deliveries(campaign_id,account_id,peer,group_id,status,started)'
                  ' VALUES(?,?,?,?,"sending",?)',
                  (other, ids['exclusive'], '120363000000000001@g.us', groups['exclusive'], now))
        assert claim(c, ids['moderate'], now) is None
        # Espera (continua pending), não é descartado nem duplicado.
        assert c.execute('SELECT status FROM marketing_deliveries WHERE campaign_id=?',
                         (cid,)).fetchone()[0] == 'pending'
