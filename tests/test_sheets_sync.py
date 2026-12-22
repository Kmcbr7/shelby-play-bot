import json
import time

from app.db import db
from app.security import encrypt
from app.sheets_sync import (build_snapshot, configured, enqueue, ensure_schema, process_due,
                             save_config, status, validate_url)

URL = 'https://script.google.com/macros/s/ABC_123-def/exec'
SECRET = 's' * 40


def reset(c):
    ensure_schema(c)
    c.execute('DELETE FROM sheets_sync_jobs')
    c.execute('DELETE FROM pix_charges')
    c.execute("DELETE FROM settings WHERE key LIKE 'sheets_sync_%'")


def seed(c):
    reset(c)
    cid = c.execute(
        "INSERT INTO customers(phone,name,ever_client,plan,expires,access,email,contact_phone) "
        "VALUES('5511999999999','=Ana',1,'Premium','31/12/2026',?,'ana@ex.com','5511999999999')",
        (encrypt('usuario:senha-super-secreta'),)).lastrowid
    oid = c.execute(
        "INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,proof,created,activation_data) "
        "VALUES(?,'telegram','123','app',5990,'paid','comprovante-secreto',?,?)",
        (cid, time.time(), encrypt('ativacao-secreta'))).lastrowid
    c.execute("INSERT INTO deliveries(order_id,customer_id,title,content,status,created,delivered_at) "
              "VALUES(?,?, 'App',?,'delivered',?,?)",
              (oid, cid, encrypt('conteudo-entrega-secreto'), time.time(), time.time()))
    c.execute("INSERT INTO pix_charges(order_id,provider,amount,copy_paste,qr_base64,public_token,status,paid_amount,created,expires,paid_at) "
              "VALUES(?,'asaas',5990,'pix-copia-secreto','qr-secreto','token-publico','paid',5990,?,?,?)",
              (oid, time.time(), time.time() + 900, time.time()))
    account = c.execute(
        "INSERT INTO service_accounts(name,channel,purpose,enabled,token,status,updated) "
        "VALUES('Robô 1','whatsapp','robot',1,?,'online',?)",
        (encrypt('token-robo-secreto'), time.time())).lastrowid
    c.execute('INSERT INTO robot_groups(account_id,peer,protected,updated) VALUES(?,?,1,?)',
              (account, 'grupo-1', time.time()))
    c.execute('INSERT INTO robot_credits(customer_id,balance,updated) VALUES(?,500,?)',
              (cid, time.time()))
    c.execute("INSERT INTO tickets(customer_id,channel,peer,category,summary,status,created) "
              "VALUES(?,'telegram','123','acesso','minha senha é segredo','open',?)",
              (cid, time.time()))
    return cid, oid


def test_snapshot_por_id_sem_segredos_nem_conteudo_de_entrega():
    with db() as c:
        seed(c)
        snapshot = build_snapshot(c)
    assert list(snapshot) == ['Clientes', 'Interessados', 'Pedidos', 'Assinaturas',
                              'Robôs e grupos', 'Shelby Coins', 'Suporte',
                              'Marketing', 'Financeiro']
    blob = json.dumps(snapshot, ensure_ascii=False)
    for secret in ('senha-super-secreta', 'comprovante-secreto', 'ativacao-secreta',
                   'conteudo-entrega-secreto', 'pix-copia-secreto', 'qr-secreto',
                   'token-publico', 'token-robo-secreto', 'minha senha é segredo'):
        assert secret not in blob
    assert snapshot['Clientes'][1][0][0].startswith('cliente:')
    assert snapshot['Clientes'][1][0][2] == "'=Ana"  # não vira fórmula
    assert snapshot['Pedidos'][1][0][9] == 'delivered'
    assert snapshot['Financeiro'][1][0][7] == 'asaas'


def test_config_criptografada_fila_sem_duplicar_e_sucesso():
    with db() as c:
        seed(c)
        save_config(c, {'url': URL, 'secret': SECRET, 'enabled': True})
        stored = [r[0] for r in c.execute(
            "SELECT value FROM settings WHERE key IN ('sheets_sync_url','sheets_sync_secret')")]
        assert URL not in stored and SECRET not in stored
        assert configured(c)
        first = enqueue(c, force=True)
        assert enqueue(c, force=True) == first
    calls = []
    result = process_due(poster=lambda url, payload: calls.append((url, payload)) or {'ok': True})
    assert result['ok'] and result['counts']['Clientes'] == 1
    assert calls[-1][1]['action'] == 'finish'
    assert all(call[1]['secret'] == SECRET for call in calls)
    with db() as c:
        info = status(c)
    assert info['last_success'] and info['pending'] == 0 and info['last_error'] == ''


def test_falha_fica_na_fila_com_retry_e_log():
    with db() as c:
        seed(c)
        save_config(c, {'url': URL, 'secret': SECRET, 'enabled': True})
        enqueue(c, force=True)
    result = process_due(poster=lambda url, payload: {'ok': False, 'error': 'planilha indisponível'})
    assert result == {'ok': False, 'job_id': result['job_id'],
                      'error': 'planilha indisponível', 'retry': True}
    with db() as c:
        info = status(c)
    assert info['pending'] == 1
    assert info['last_job']['attempts'] == 1
    assert info['last_error'] == 'planilha indisponível'


def test_url_precisa_ser_apps_script_exec():
    assert validate_url(URL) == URL
    for bad in ('https://docs.google.com/spreadsheets/d/abc',
                'http://script.google.com/macros/s/abc/exec',
                'https://evil.example/macros/s/abc/exec'):
        try:
            validate_url(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
