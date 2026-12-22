"""Bug 21/12: contatos selecionados e grupos não apareciam no Marketing.

Causa: contato que falou pelo número principal tem identidade sem o
prefixo conn:<id>: e era descartado da lista da conexão de Marketing.
Agora aparece (autorizado marcável; sem autorização, bloqueado com
motivo). Grupo sem sincronização ganha estado claro + sincronizar.
"""
import time

from app.campaign_delivery import authorized_contacts, people_selection
from app.db import db


def account(c, channel='whatsapp', purpose='both'):
    return c.execute(
        'INSERT INTO service_accounts(name,channel,purpose,marketing,attendance,status,updated)'
        ' VALUES(?,?,?,1,1,"connected",?)',
        ('Teste', channel, purpose, time.time())).lastrowid


def person(c, name, phone, peer, channel='whatsapp', consent=None, days_ago=0):
    cid = c.execute('INSERT INTO customers(phone,name) VALUES(?,?)',
                    (phone, name)).lastrowid
    c.execute('INSERT INTO identities VALUES(?,?,?)', (channel, peer, cid))
    if consent:
        c.execute('INSERT INTO marketing_consents(customer_id,channel,status,updated)'
                  ' VALUES(?,?,?,?)', (cid, channel, consent, time.time()))
    c.execute('INSERT INTO conversations(channel,peer,last_seen) VALUES(?,?,?)',
              (channel, peer, time.time() - days_ago * 86400))
    return cid


def test_contato_do_numero_principal_aparece_na_conexao():
    with db() as c:
        acc_id = account(c)
        recente = person(c, 'Ana Recente', '5562999990001',
                         '5562999990001@c.us', consent='opted_in')
        antiga = person(c, 'Bia Antiga', '5562999990002',
                        '5562999990002@c.us', consent='opted_in', days_ago=95)
        sem = person(c, 'Caio Sem', '5562999990003', '5562999990003@c.us')
        outra = person(c, 'Duda Outra', '5562999990004',
                       'conn:999:5562999990004@c.us', consent='opted_in')
        acc = dict(c.execute('SELECT * FROM service_accounts WHERE id=?',
                             (acc_id,)).fetchone())
        data = authorized_contacts(c, acc)
        by_id = {x['id']: x for x in data['contacts']}
        assert by_id[recente]['authorized'] is True
        assert by_id[recente]['days_since'] == 0
        assert by_id[antiga]['authorized'] is True
        assert by_id[antiga]['days_since'] >= 90
        # Sem autorização: aparece bloqueado, com motivo, nunca some.
        assert by_id[sem]['authorized'] is False
        assert 'não autorizou' in by_id[sem]['reason']
        # Identidade de outra conexão extra não mistura.
        assert outra not in by_id
        # Seleção só libera autorizado; destino é o telefone.
        ok, problems = people_selection(c, None, acc, [recente, sem])
        assert [x['peer'] for x in ok] == ['5562999990001@c.us']
        assert problems and 'Caio Sem' in problems[0]


def test_telegram_so_contato_do_proprio_bot():
    with db() as c:
        acc_id = account(c, channel='telegram', purpose='marketing')
        person(c, 'Eva Main', '5562999990005', '123456',
               channel='telegram', consent='opted_in')
        do_bot = person(c, 'Fabio Bot', '5562999990006',
                        f'conn:{acc_id}:654321', channel='telegram',
                        consent='opted_in')
        acc = dict(c.execute('SELECT * FROM service_accounts WHERE id=?',
                             (acc_id,)).fetchone())
        ids = [x['id'] for x in authorized_contacts(c, acc)['contacts']]
        assert ids == [do_bot]


def test_tela_contatos_e_grupos_sem_duplicar_vazio():
    js = open('app/static/shelby-play/marketing-simple-pro.js').read()
    css = open('app/static/shelby-play/marketing-simple-pro.css').read()
    assert 'Aguardando autorização' in js
    assert 'data-mk-group-sync' in js and "action:'groups'" in js
    assert 'aguardando conexão por QR Code/código' in js
    assert js.count('data-mk-contact-empty') == 2  # render + busca no filtro
    assert '.mk-picker-tools button{height:46px' in css
    assert 'padding-bottom:84px' in css
