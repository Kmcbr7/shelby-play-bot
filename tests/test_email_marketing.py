"""E-mail marketing: consentimento, SAIR, limites Brevo e backup planilha."""
import os
import sqlite3
import sys
import tempfile
import time
import zipfile
import io

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from app.email_marketing import (DAILY_CAP, backup_now, capture_email, eligible,
                                 export_csv, export_xlsx, send_campaign,
                                 summary, sync_from_customers, unsubscribe)

NOW = 1_800_000_000.0


def conn():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    return c


def test_sem_consentimento_nao_recebe():
    c = conn()
    capture_email(c, 'a@ex.com', 'Ana', consent=False, now=NOW)
    capture_email(c, 'b@ex.com', 'Bia', consent=True, now=NOW)
    e = eligible(c, NOW)
    assert [x['email'] for x in e['eligible']] == ['b@ex.com']
    assert summary(c, NOW)['pending'] == 1


def test_sair_e_definitivo_ate_novo_optin():
    c = conn()
    capture_email(c, 'a@ex.com', 'Ana', consent=True, now=NOW)
    token = c.execute('SELECT token FROM email_marketing_contacts').fetchone()[0]
    assert unsubscribe(c, token, NOW) == 'a@ex.com'
    capture_email(c, 'a@ex.com', 'Ana', consent=False, now=NOW + 10)
    assert eligible(c, NOW + 10)['eligible'] == []
    capture_email(c, 'a@ex.com', 'Ana', consent=True, now=NOW + 20)
    assert len(eligible(c, NOW + 20)['eligible']) == 1


def test_envio_com_rodape_sair_e_cooldown():
    c = conn()
    capture_email(c, 'a@ex.com', 'Ana Souza', consent=True, now=NOW)
    sent = []
    r = send_campaign(c, 'Promo', 'Novidade Shelby', 'Oi {primeiro_nome}, chegou novidade!',
                      lambda *a: sent.append(a), base_url='https://shelby.ex',
                      now=NOW, sleep=lambda s: None, approved=True)
    assert r['sent'] == 1
    assert 'Oi Ana' in sent[0][2] and '/email/sair/' in sent[0][2]
    # cooldown 3 dias: segunda campanha no dia seguinte não reenvia
    r2 = send_campaign(c, 'Promo2', 'Outra', 'Mensagem de teste aqui',
                       lambda *a: sent.append(a), now=NOW + 86400, sleep=lambda s: None, approved=True)
    assert r2['sent'] == 0 and len(sent) == 1


def test_teto_diario_reserva_transacional():
    c = conn()
    for i in range(DAILY_CAP + 5):
        capture_email(c, f'u{i}@ex.com', 'U', consent=True, now=NOW)
    sent = []
    r = send_campaign(c, 'Promo', 'Assunto', 'Mensagem de teste aqui',
                      lambda *a: sent.append(a), now=NOW, sleep=lambda s: None, approved=True)
    assert r['sent'] == DAILY_CAP == 250  # Brevo free 300, 50 reservados


def test_sync_clientes_sem_presumir_consentimento():
    c = conn()
    c.execute('CREATE TABLE customers(id INTEGER PRIMARY KEY,name TEXT,email TEXT)')
    c.execute("INSERT INTO customers VALUES(1,'Ana','ana@ex.com')")
    assert sync_from_customers(c, NOW) == 1
    assert summary(c, NOW)['pending'] == 1
    assert eligible(c, NOW)['eligible'] == []


def test_backup_csv_xlsx_e_rotacao():
    c = conn()
    capture_email(c, 'a@ex.com', 'Ana', consent=True, now=NOW)
    assert b'a@ex.com' in export_csv(c)
    xlsx = export_xlsx(c)
    with zipfile.ZipFile(io.BytesIO(xlsx)) as z:
        assert 'xl/worksheets/sheet1.xml' in z.namelist()
        assert b'a@ex.com' in z.read('xl/worksheets/sheet1.xml')
    with tempfile.TemporaryDirectory() as d:
        old = os.path.join(d, 'backups')
        os.makedirs(old)
        stale = os.path.join(old, 'email-contatos-2020-01-01.csv')
        open(stale, 'w').write('x')
        os.utime(stale, (NOW - 40 * 86400, NOW - 40 * 86400))
        paths = backup_now(c, d, now=NOW)
        assert len(paths) == 2 and all(os.path.exists(p) for p in paths)
        assert not os.path.exists(stale)


def test_dry_run_nao_envia():
    c = conn()
    capture_email(c, 'a@ex.com', 'Ana', consent=True, now=NOW)
    r = send_campaign(c, 'P', 'Assunto', 'Mensagem de teste aqui',
                      lambda *a: (_ for _ in ()).throw(AssertionError),
                      now=NOW, dry_run=True)
    assert r['would_send'] == 1
