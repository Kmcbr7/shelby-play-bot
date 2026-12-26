"""Entrega automática: cofre na Área do Cliente, aviso no chat, idempotente.

Produto sem conteúdo cadastrado não finge entrega (pendente de configuração).
Plano novo/App TV manual seguem aguardando ativação dele, com estado claro.
Renovação de cliente ativo estende a validade e entrega sozinha.
"""
import json
import time

from app import email_smtp
from app.db import db
from app.delivery import after_payment, vault
from app.orders import apply_action
from app.security import encrypt

PEER = '5562999990001@c.us'


def customer(c, **kw):
    cols = {'phone': '5562999990001', 'contact_phone': '5562999990001',
            'name': 'Ana Souza', 'email': 'ana@example.com'}
    cols.update(kw)
    keys = ','.join(cols)
    marks = ','.join('?' * len(cols))
    return c.execute(f'INSERT INTO customers({keys}) VALUES({marks})',
                     tuple(cols.values())).lastrowid


def order(c, cid, **kw):
    cols = {'customer_id': cid, 'channel': 'whatsapp', 'peer': PEER,
            'purpose': 'purchase', 'amount': 4990, 'status': 'awaiting_payment',
            'created': time.time()}
    cols.update(kw)
    keys = ','.join(cols)
    marks = ','.join('?' * len(cols))
    return c.execute(f'INSERT INTO orders({keys}) VALUES({marks})',
                     tuple(cols.values())).lastrowid


def texts(c, peer=PEER):
    return [json.loads(r[0])['text'] for r in
            c.execute('SELECT payload FROM outbox WHERE peer=? ORDER BY id', (peer,))]


def test_app_com_conteudo_entrega_sozinho_no_cofre_e_avisa_no_chat():
    with db() as c:
        cid = customer(c)
        aid = c.execute(
            "INSERT INTO apps(name,price,validity,instructions,active,license_type,delivery_mode,delivery_content)"
            " VALUES('Player Pro',4990,'anual','Abra o app e cole a licença.',1,'paid','automatic',?)",
            (encrypt('Licença: ABCD-1234'),)).lastrowid
        oid = order(c, cid, app_id=aid)
        apply_action(c, oid, 'paid', 'admin')
        assert c.execute('SELECT status FROM orders WHERE id=?', (oid,)).fetchone()[0] == 'fulfilled'
        entregas = vault(c, cid)
        assert len(entregas) == 1 and entregas[0]['status'] == 'delivered'
        assert 'ABCD-1234' in entregas[0]['content']
        assert any('Área do Cliente' in t for t in texts(c))
        # Idempotente: chamar de novo não duplica entrega nem aviso.
        before = len(texts(c))
        assert after_payment(c, oid)['already'] is True
        assert len(vault(c, cid)) == 1 and len(texts(c)) == before


def test_entrega_automatica_enfileira_email_uma_vez(monkeypatch):
    monkeypatch.setattr(email_smtp, 'enabled', lambda cfg: True)
    monkeypatch.setattr(email_smtp, 'snapshot', lambda c: {'email_receipt_enabled': 'true'})
    with db() as c:
        cid = customer(c)
        aid = c.execute(
            "INSERT INTO apps(name,price,validity,active,license_type,delivery_mode,delivery_content)"
            " VALUES('Player Pro',4990,'anual',1,'paid','automatic',?)",
            (encrypt('Licença: EMAIL-123'),)).lastrowid
        oid = order(c, cid, app_id=aid)
        apply_action(c, oid, 'paid', 'admin')
        row = c.execute("SELECT * FROM email_outbox WHERE kind='delivery'").fetchone()
        assert row and row['recipient'] == 'ana@example.com'
        assert 'EMAIL-123' in row['body_text'] and 'EMAIL-123' in row['body_html']
        assert c.execute("SELECT count(*) FROM email_outbox WHERE kind='delivery'").fetchone()[0] == 1
        assert after_payment(c, oid)['already'] is True
        assert c.execute("SELECT count(*) FROM email_outbox WHERE kind='delivery'").fetchone()[0] == 1


def test_app_automatico_sem_conteudo_fica_pendente_sem_fingir_entrega():
    with db() as c:
        cid = customer(c)
        aid = c.execute(
            "INSERT INTO apps(name,price,validity,active,license_type,delivery_mode,delivery_content)"
            " VALUES('Player Pro',4990,'anual',1,'paid','automatic','')").lastrowid
        oid = order(c, cid, app_id=aid)
        apply_action(c, oid, 'paid', 'admin')
        assert c.execute('SELECT status FROM orders WHERE id=?', (oid,)).fetchone()[0] == 'paid'
        entregas = vault(c, cid)
        assert entregas[0]['status'] == 'pending_config' and entregas[0]['content'] == ''


def test_app_manual_e_plano_novo_aguardam_ativacao_com_estado_claro():
    with db() as c:
        cid = customer(c)
        aid = c.execute(
            "INSERT INTO apps(name,price,validity,active,license_type,delivery_mode)"
            " VALUES('Player Pro',4990,'anual',1,'paid','manual')").lastrowid
        oid = order(c, cid, app_id=aid)
        apply_action(c, oid, 'paid', 'admin')
        assert vault(c, cid)[0]['status'] == 'manual_activation'
        # Ele ativa e confirma: a entrega manual também cai no cofre.
        apply_action(c, oid, 'fulfilled', 'admin', access='Licença ativada', expires='31/12/2027')
        entregas = vault(c, cid)
        assert entregas[0]['status'] == 'delivered' and 'Licença ativada' in entregas[0]['content']

        pid = c.execute("SELECT id FROM plans WHERE tier='Start' AND days=30").fetchone()[0]
        oid2 = order(c, cid, plan_id=pid)
        apply_action(c, oid2, 'paid', 'admin')
        assert vault(c, cid)[0]['status'] == 'manual_supplier'


def test_renovacao_estende_validade_e_entrega_sozinha():
    with db() as c:
        cid = customer(c, ever_client=1, plan='Start', devices=1,
                       expires='31/12/2099', access=encrypt('Usuário: ana\nSenha: segredo'))
        pid = c.execute("SELECT id FROM plans WHERE tier='Start' AND days=30").fetchone()[0]
        oid = order(c, cid, plan_id=pid, purpose='renewal')
        apply_action(c, oid, 'paid', 'admin')
        row = c.execute('SELECT status FROM orders WHERE id=?', (oid,)).fetchone()
        assert row[0] == 'fulfilled'
        expires = c.execute('SELECT expires FROM customers WHERE id=?', (cid,)).fetchone()[0]
        assert expires.endswith('/2100')  # 31/12/2099 + 30 dias
        entregas = vault(c, cid)
        assert entregas[0]['status'] == 'delivered' and 'Renovação' in entregas[0]['title']
        assert any('Renovação liberada automaticamente' in t for t in texts(c))
