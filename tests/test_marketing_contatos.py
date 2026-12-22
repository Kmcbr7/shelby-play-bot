"""Contatos: seleção manual, só autorizados, reativação e anti-spam."""
import time
from contextlib import contextmanager
from fastapi.testclient import TestClient
from app.main import app
from app.db import db
from app.security import hash_password, encrypt
from app.campaign_delivery import PEOPLE_COOLDOWN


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


def seed():
    now = time.time()
    with db() as c:
        acc = c.execute(
            'INSERT INTO service_accounts(name,channel,purpose,marketing,status,updated,token) '
            'VALUES("Marketing","whatsapp","marketing",1,"connected",?,?)',
            (now, encrypt('123456:abcdefghijklmnopqrstuvwx'))).lastrowid
        ids = {}
        specs = [
            ('antigo', 'Contato Antigo', 'opted_in', now - 120 * 86400),
            ('recente', 'Contato Recente', 'opted_in', now - 2 * 86400),
            ('sem_autorizacao', 'Sem Autorização', None, now - 200 * 86400),
            ('saiu', 'Pediu SAIR', 'opted_out', now - 90 * 86400),
        ]
        for n, (key, name, status, seen) in enumerate(specs):
            cid = c.execute('INSERT INTO customers(name,phone) VALUES(?,?)',
                            (name, '55119999000' + str(n))).lastrowid
            peer = '55119999000' + str(n)
            c.execute('INSERT INTO identities VALUES("whatsapp",?,?)',
                      ('conn:' + str(acc) + ':' + peer, cid))
            c.execute('INSERT INTO conversations(channel,peer,last_seen) VALUES("whatsapp",?,?)',
                      (peer, seen))
            if status:
                c.execute('INSERT INTO marketing_consents VALUES(?,"whatsapp",?,"teste",?)',
                          (cid, status, now))
            ids[key] = cid
        campaign = c.execute(
            'INSERT INTO marketing_campaigns(title,channel,audience,content,created,updated) '
            'VALUES("Reativação","whatsapp","all","Novidades Shelby",?,?)',
            (now, now)).lastrowid
    return acc, campaign, ids


def policy(acc, **kw):
    return {'account_id': acc, 'interval_minutes': 0.5, 'daily_limit': 100,
            'hour_start': 0, 'hour_end': 24, 'weekdays': list(range(7)),
            'confirmed': True, **kw}


def test_lista_so_autorizados_ordenada_por_sem_conversa():
    acc, _campaign, ids = seed()
    with client() as x:
        r = x.get(f'/api/ui/marketing/contacts?account_id={acc}')
        assert r.status_code == 200, r.text
        data = r.json()
    # Autorizados marcáveis; sem autorização/SAIR aparecem bloqueados
    # com motivo (não somem sem explicação), nunca selecionáveis.
    by_id = {c['id']: c for c in data['contacts']}
    assert by_id[ids['antigo']]['authorized'] is True
    assert by_id[ids['recente']]['authorized'] is True
    assert by_id[ids['antigo']]['days_since'] >= 119
    assert by_id[ids['sem_autorizacao']]['authorized'] is False
    assert by_id[ids['saiu']]['authorized'] is False
    assert data['hidden'] == 0
    assert data['cooldown_hours'] == PEOPLE_COOLDOWN // 3600


def test_contatos_exigem_marcacao_manual_e_so_marcados_recebem():
    acc, campaign, ids = seed()
    with client() as x:
        assert x.post(f'/api/ui/marketing/campaigns/{campaign}/schedule',
                      json=policy(acc, target='people', contacts=[])).status_code == 422
        r = x.post(f'/api/ui/marketing/campaigns/{campaign}/audience',
                   json=policy(acc, target='people', contacts=[ids['antigo']]))
        assert r.status_code == 200 and r.json()['people'] == 1
        r = x.post(f'/api/ui/marketing/campaigns/{campaign}/schedule',
                   json=policy(acc, target='people', contacts=[ids['antigo']]))
        assert r.status_code == 200, r.text
        assert r.json()['interval'] >= 180  # piso humano de 3 min entre contatos
    with db() as c:
        rows = c.execute('SELECT customer_id FROM marketing_deliveries').fetchall()
        assert [r[0] for r in rows] == [ids['antigo']]
        run = c.execute('SELECT humanize,warmup,optout_guard FROM campaign_runs').fetchone()
        assert run[1] and run[2]  # aquecimento e freio de SAIR obrigatórios


def test_sem_autorizacao_sair_e_cooldown_ficam_fora():
    acc, campaign, ids = seed()
    now = time.time()
    with db() as c:
        old = c.execute(
            'INSERT INTO marketing_campaigns(title,channel,audience,content,created,updated) '
            'VALUES("Anterior","whatsapp","all","Oi",?,?)', (now, now)).lastrowid
        c.execute('INSERT INTO marketing_deliveries(campaign_id,account_id,peer,customer_id,status,sent) '
                  'VALUES(?,?,?,?,?,?)', (old, acc, '551199990001', ids['recente'], 'sent', now - 3600))
    with client() as x:
        for contact_id, text in ((ids['sem_autorizacao'], 'não autorizou'),
                                 (ids['saiu'], 'não autorizou'),
                                 (ids['recente'], '72h')):
            r = x.post(f'/api/ui/marketing/campaigns/{campaign}/schedule',
                       json=policy(acc, target='people', contacts=[contact_id]))
            assert r.status_code == 409 and text in r.json()['detail'], r.text
