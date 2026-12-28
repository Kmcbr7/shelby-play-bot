"""Serviço mensal de robôs para grupos no fluxo de Serviços.

Sem especificar nomes de robôs no catálogo e sem preço inventado:
valor mensal a definir, pedido pelo formulário (❓ Tirar dúvidas).
"""
import json

from app.db import db
from app.flow import AUTOMATION, GROUP_ROBOTS, SERVICE_DETAILS, SERVICE_ITEMS, SERVICES, handle

PHONE = '5511977775555'
_serial = 0
ROBOT_NAMES = ['akame', 'venom', 'lady', 'uzumaki', 'sakura', 'aleatory', 'takeshi', 'zapgram']


def step(c, action='', text='', channel='whatsapp'):
    global _serial
    _serial += 1
    peer = PHONE + '@c.us' if channel == 'whatsapp' else '555001'
    result = handle(c, dict(channel=channel, peer=peer, event_id=f'robos:{_serial}',
                            verified_phone=PHONE, name='Maria Silva', action=action, text=text))
    row = c.execute('SELECT payload FROM outbox WHERE channel=? AND peer=? ORDER BY id DESC',
                    (channel, peer)).fetchone()
    return result, json.loads(row[0]) if row else {}


def test_catalogo_sem_nomes_de_robos_e_sem_preco():
    assert ['group_robots', '👑 Bot Gestor'] in AUTOMATION
    assert 'group_robots' not in dict(SERVICES)
    texto = json.dumps([GROUP_ROBOTS, {k: SERVICE_DETAILS[k] for k in SERVICE_ITEMS
                                       if k.startswith('svc_group_robots:')}], ensure_ascii=False).lower()
    for nome in ROBOT_NAMES:
        assert nome not in texto
    assert 'r$' not in texto
    assert 'a definir' in texto


def test_fluxo_servicos_robos_grupos_formulario():
    with db() as c:
        step(c, 'home')
        _, p = step(c, 'services')
        assert 'group_robots' not in dict(p['options'])
        _, p = step(c, 'automation')
        assert dict(p['options'])['group_robots'] == '👑 Bot Gestor'
        _, p = step(c, 'group_robots')
        assert 'svc_group_robots:monthly' in dict(p['options'])
        assert 'faq:group_robots' in dict(p['options'])
        _, p = step(c, 'svc_group_robots:monthly')
        assert 'mensal' in p['text'].lower()
        assert 'a definir' in p['text']
        assert 'formulário' in p['text']
        assert 'Quantidade de grupos' in p['text']
        for nome in ROBOT_NAMES:
            assert nome not in p['text'].lower()
        assert 'faq:svc_group_robots:monthly' in dict(p['options'])
        # Interesse registrado para segmentação.
        tags = [r[0] for r in c.execute('SELECT interest FROM customer_interests')]
        assert 'interesse:servico:robos-grupos' in tags


def test_tirar_duvidas_robos_grupos():
    with db() as c:
        step(c, 'home')
        step(c, 'services')
        step(c, 'group_robots')
        _, p = step(c, 'faq:group_robots')
        assert 'Bot Gestor' in p['text']
