"""Regressões da segmentação: histórico de compras, Pix por pedido e filtros."""
import time

from app.db import db
from app.segmentation import tags_for, parse_filters, matches


def customer(ever_client=0, expires=''):
    return db().execute(
        'INSERT INTO customers(phone,name,ever_client,expires) VALUES(?,?,?,?)',
        (f'5511999{time.time_ns() % 10000000:07d}', 'Cliente teste', ever_client, expires)
    ).lastrowid


def order(cid, status):
    with db() as c:
        return c.execute(
            'INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,created) '
            'VALUES(?,?,?,?,?,?,?)',
            (cid, 'whatsapp', '5511999999999', 'plan', 5000, status, time.time())
        ).lastrowid


def charge(oid, status, expires):
    with db() as c:
        c.execute(
            'INSERT INTO pix_charges(order_id,provider,amount,status,created,expires) '
            'VALUES(?,?,?,?,?,?)',
            (oid, 'test', 5000, status, time.time(), expires)
        )


def get_customer(c, cid):
    return c.execute('SELECT * FROM customers WHERE id=?', (cid,)).fetchone()


def test_pix_expirado_de_pedido_antigo_nao_classifica_pedido_novo_como_abandonado():
    with db() as c:
        cid = c.execute(
            'INSERT INTO customers(phone,name,ever_client) VALUES(?,?,0)',
            ('5511999990001', 'Cliente com histórico')
        ).lastrowid
        old = c.execute(
            'INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,created) '
            'VALUES(?,?,?,?,?,?,?)',
            (cid, 'whatsapp', 'peer', 'plan', 5000, 'paid', time.time() - 100)
        ).lastrowid
        c.execute(
            'INSERT INTO pix_charges(order_id,provider,amount,status,created,expires) '
            'VALUES(?,?,?,?,?,?)',
            (old, 'test', 5000, 'expired', time.time() - 100, time.time() - 50)
        )
        current = c.execute(
            'INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,created) '
            'VALUES(?,?,?,?,?,?,?)',
            (cid, 'whatsapp', 'peer', 'plan', 5000, 'awaiting_payment', time.time())
        ).lastrowid
        c.execute(
            'INSERT INTO pix_charges(order_id,provider,amount,status,created,expires) '
            'VALUES(?,?,?,?,?,?)',
            (current, 'test', 5000, 'pending', time.time(), time.time() + 900)
        )
        tags = set(tags_for(c, get_customer(c, cid)))
    assert 'comprou' in tags
    assert 'aguardando-pix' in tags
    assert 'abandonou-pix' not in tags


def test_pedido_em_conferencia_nao_e_pix_abandonado_e_preserva_compra_anterior():
    with db() as c:
        cid = c.execute(
            'INSERT INTO customers(phone,name,ever_client) VALUES(?,?,0)',
            ('5511999990002', 'Cliente recorrente')
        ).lastrowid
        c.execute(
            'INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,created) '
            'VALUES(?,?,?,?,?,?,?)',
            (cid, 'whatsapp', 'peer', 'plan', 5000, 'paid', time.time() - 100)
        )
        oid = c.execute(
            'INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,created) '
            'VALUES(?,?,?,?,?,?,?)',
            (cid, 'whatsapp', 'peer', 'plan', 5000, 'review', time.time())
        ).lastrowid
        c.execute(
            'INSERT INTO pix_charges(order_id,provider,amount,status,created,expires) '
            'VALUES(?,?,?,?,?,?)',
            (oid, 'test', 5000, 'expired', time.time(), time.time() - 10)
        )
        tags = set(tags_for(c, get_customer(c, cid)))
    assert 'comprou' in tags
    assert 'aguardando-conferencia' in tags
    assert 'aguardando-pix' not in tags
    assert 'abandonou-pix' not in tags


def test_pix_atual_expirado_classifica_abandono():
    with db() as c:
        cid = c.execute(
            'INSERT INTO customers(phone,name,ever_client) VALUES(?,?,0)',
            ('5511999990003', 'Interessado')
        ).lastrowid
        oid = c.execute(
            'INSERT INTO orders(customer_id,channel,peer,purpose,amount,status,created) '
            'VALUES(?,?,?,?,?,?,?)',
            (cid, 'whatsapp', 'peer', 'plan', 5000, 'awaiting_payment', time.time())
        ).lastrowid
        c.execute(
            'INSERT INTO pix_charges(order_id,provider,amount,status,created,expires) '
            'VALUES(?,?,?,?,?,?)',
            (oid, 'test', 5000, 'pending', time.time(), time.time() - 10)
        )
        tags = set(tags_for(c, get_customer(c, cid)))
    assert 'abandonou-pix' in tags
    assert 'aguardando-pix' not in tags


def test_parse_filters_normaliza_string_e_remove_duplicados():
    assert parse_filters({'tags': 'interesse:tv'}) == ['interesse:tv']
    assert parse_filters({'tags': ['ativo', 'ativo', 'vencendo', '']}) == ['ativo', 'vencendo']
    assert parse_filters({'tags': 42}) == []


def test_interesse_app_tv_e_tv_live_sao_etiquetas_distintas():
    assert parse_filters({'tags': ['interesse:produto:apps-tv']}) == ['interesse:produto:apps-tv']
    assert parse_filters({'tags': ['interesse:tv']}) == ['interesse:tv']
