"""Marketing Telegram: contatos do bot, grupos/canais, minutos, loop e SAIR."""
import time
from app.db import db
from app.campaign_delivery import claim, complete, PEOPLE_INTERVAL_MIN
from tests.test_marketing_grupos import client, seed, add_group, policy


def test_telegram_channel_kind_and_footer():
    acc, cid = seed(people=0)
    g = add_group(acc, '-100555000', 'Canal Shelby')
    with db() as c:
        c.execute("UPDATE marketing_groups SET kind='channel' WHERE id=?", (g,))
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                   json=policy(acc, target='groups', groups=[g],
                               interval_minutes=2))
        assert r.status_code == 200, r.text
        assert r.json()['channel'] == 'telegram'
        assert r.json()['interval'] >= 300  # piso de grupo/canal vence os 2 min
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        job = claim(c, acc, time.time())
        assert job and 'administrador do canal' in job['payload']['text']


def test_interval_minutes_floor_for_people():
    acc, cid = seed(people=1)
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                   json=policy(acc, target='people', interval_minutes=0.5))
        assert r.status_code == 200, r.text
        assert r.json()['interval'] == PEOPLE_INTERVAL_MIN


def test_loop_requires_seven_days_and_reschedules():
    acc, cid = seed(people=1)
    with client() as x:
        assert x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                      json=policy(acc, target='people',
                                  repeat_days=3)).status_code == 422
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                   json=policy(acc, target='people', repeat_days=7))
        assert r.status_code == 200, r.text
    now = time.time()
    with db() as c:
        c.execute("UPDATE marketing_deliveries SET status='sent',sent=?", (now,))
        complete(c, cid, now)
        run = c.execute('SELECT * FROM campaign_runs').fetchone()
        assert run['status'] == 'running' and run['cycles'] == 1
        assert run['start_at'] >= now + 6 * 86400
        pending = c.execute(
            "SELECT count(*) FROM marketing_deliveries WHERE status='pending'"
        ).fetchone()[0]
        assert pending == 1  # próximo ciclo revalida consentimento no claim


def test_group_sair_suppresses_and_blocks():
    acc, cid = seed(people=0)
    g = add_group(acc, '-100777000', 'Grupo que saiu')
    with db() as c:
        # É o que o worker grava ao receber SAIR do admin no grupo.
        c.execute('INSERT INTO marketing_suppressions VALUES("telegram",?,?)',
                  ('-100777000', time.time()))
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                   json=policy(acc, target='groups', groups=[g]))
        assert r.status_code == 409 and 'SAIR' in r.json()['detail']


def test_loop_preserves_sent_history_and_delays_overrun_cycle():
    acc, cid = seed(people=1)
    with client() as x:
        r = x.post(f'/api/ui/marketing/campaigns/{cid}/schedule',
                   json=policy(acc, target='people', repeat_days=7))
        assert r.status_code == 200, r.text
    now = time.time()
    with db() as c:
        # Ciclo que atrasou: começou há 10 dias, último envio foi agora.
        c.execute("UPDATE campaign_runs SET start_at=?", (now - 10 * 86400,))
        c.execute("UPDATE marketing_deliveries SET status='sent',sent=?", (now,))
        complete(c, cid, now)
        run = c.execute('SELECT * FROM campaign_runs').fetchone()
        assert run['start_at'] >= now + 3 * 86400 - 5
        row = c.execute('SELECT status,sent FROM marketing_deliveries').fetchone()
        assert row['status'] == 'pending' and row['sent'] == now
