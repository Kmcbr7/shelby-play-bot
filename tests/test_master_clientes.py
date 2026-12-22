from app.db import db
from app.marketing import audience_preview
from app.campaign_delivery import recipients
from test_panel_v2 import admin


def seed():
    with db() as c:
        c.execute('INSERT INTO customers(name,phone,ever_client) VALUES("Cliente Um","5511911111111",1)')
        c.execute('INSERT INTO customers(name,phone,ever_client) VALUES("Interessado","5511922222222",0)')
        dono = c.execute('INSERT INTO customers(name,phone,ever_client) VALUES("Dono Telegram",NULL,0)').lastrowid
        c.execute('INSERT INTO identities VALUES("telegram","123456789",?)', (dono,))
        c.execute('INSERT INTO orders(customer_id,channel,peer,status,amount,created) VALUES(?,"telegram","123456789","paid",1000,1)', (dono,))
        dono_w = c.execute('INSERT INTO customers(name,phone,ever_client) VALUES("Dono WhatsApp","5511944444444",1)').lastrowid
        c.execute('UPDATE settings SET value="123456789" WHERE key="master_telegram_ids"')
        c.execute('UPDATE settings SET value="5511944444444" WHERE key="master_whatsapp_phones"')
        # Mesmo com a Área Master desligada no bot, quem está cadastrado fica separado.
        c.execute('UPDATE settings SET value="false" WHERE key="master_enabled"')
    return dono, dono_w


def test_master_fora_de_todos_clientes_contatos_e_contagens():
    seed()
    with admin() as client:
        padrao = client.get('/api/ui/list/customers').json()
        assert padrao['counts'] == {'all': 2, 'clients': 1, 'contacts': 1, 'archived': 0}
        assert {r['name'] for r in padrao['items']} == {'Cliente Um', 'Interessado'}
        assert client.get('/api/ui/list/customers?segment=clients').json()['total'] == 1
        assert client.get('/api/ui/list/customers?segment=contacts').json()['total'] == 1
        # Sem aba/categoria Master: dono simplesmente não aparece em lugar nenhum.
        assert client.get('/api/ui/list/customers?segment=master').status_code == 422
        assert not any(r['is_master'] for r in padrao['items'])
        # Busca global e Visão geral também não misturam Master.
        assert client.get('/api/ui/search?q=Dono').json()['items'] == []
        assert client.get('/api/ui/overview').json()['customers'] == 1


def test_virar_master_move_sem_apagar_historico_e_volta_ao_sair():
    dono, _ = seed()
    with admin() as client:
        detalhe = client.get(f'/api/ui/customer/{dono}').json()
        assert detalhe['customer']['is_master'] is True
        assert len(detalhe['orders']) == 1
        with db() as c:
            c.execute('UPDATE settings SET value="" WHERE key="master_telegram_ids"')
        volta = client.get('/api/ui/list/customers?segment=contacts').json()
        assert 'Dono Telegram' in {r['name'] for r in volta['items']}
        assert volta['counts']['contacts'] == 2 and volta['counts']['all'] == 3
        with db() as c:
            c.execute('UPDATE settings SET value="123456789" WHERE key="master_telegram_ids"')
        assert client.get('/api/ui/list/customers?segment=contacts').json()['total'] == 1
        assert len(client.get(f'/api/ui/customer/{dono}').json()['orders']) == 1


def test_master_fora_de_campanhas():
    dono, dono_w = seed()
    with db() as c:
        cliente = c.execute('SELECT id FROM customers WHERE name="Cliente Um"').fetchone()[0]
        for cid, phone in [(cliente, '5511911111111'), (dono_w, '5511944444444')]:
            c.execute('INSERT INTO marketing_consents VALUES(?,"whatsapp","opted_in","autorizou no atendimento",1)', (cid,))
            c.execute('INSERT OR IGNORE INTO identities VALUES("whatsapp",?,?)', ('conn:1:' + phone, cid))
        preview = audience_preview(c, 'whatsapp', 'all')
        assert preview['authorized'] == 1 and preview['eligible'] == 1 and preview['segment'] == 1
        campanha = {'audience': 'all', 'audience_filters': None}
        alvos = recipients(c, campanha, {'id': 1, 'channel': 'whatsapp'}, 'people', [], contacts=[cliente, dono_w], strict=False)['targets']
        assert [a['customer_id'] for a in alvos] == [cliente]


def test_bulk_archive_nao_alcanca_dono():
    dono, _ = seed()
    with admin() as client:
        for segment in ('all', 'clients', 'contacts'):
            r = client.post('/api/ui/customers/bulk-archive',
                            json=dict(ids=[dono], segment=segment, archived=True, confirmed=True))
            assert r.status_code == 409
