from app.db import db
from test_panel_v2 import admin


def seed_tres():
    with db() as c:
        c.execute('INSERT INTO customers(name,phone,ever_client) VALUES("Cliente Um","5511911111111",1)')
        c.execute('INSERT INTO customers(name,phone,ever_client) VALUES("Cliente Dois","5511922222222",1)')
        # Cadastro sem a marca "já é cliente" (contato/interessado, ex.: veio do bot/teste
        # ou foi salvo com a caixinha desmarcada): era o que sumia da lista.
        c.execute('INSERT INTO customers(name,phone,ever_client) VALUES("Cliente Tres","5511933333333",0)')


def test_lista_padrao_mostra_todos_os_cadastros():
    seed_tres()
    with admin() as client:
        padrao = client.get('/api/ui/list/customers').json()
        assert padrao['total'] == 3
        assert {r['name'] for r in padrao['items']} == {'Cliente Um', 'Cliente Dois', 'Cliente Tres'}
        assert padrao['counts'] == {'all': 3, 'clients': 2, 'contacts': 1, 'archived': 0}
        assert client.get('/api/ui/list/customers?segment=all').json()['total'] == 3
        assert client.get('/api/ui/list/customers?segment=clients').json()['total'] == 2
        assert client.get('/api/ui/list/customers?segment=contacts').json()['total'] == 1


def test_contagem_bate_com_arquivados_e_busca():
    seed_tres()
    with db() as c:
        c.execute('UPDATE customers SET archived=1 WHERE name="Cliente Tres"')
    with admin() as client:
        padrao = client.get('/api/ui/list/customers').json()
        assert padrao['total'] == 2
        assert padrao['counts'] == {'all': 2, 'clients': 2, 'contacts': 0, 'archived': 1}
        assert client.get('/api/ui/list/customers?status=archived').json()['total'] == 1
        busca = client.get('/api/ui/list/customers?q=Cliente').json()
        assert busca['total'] == 2 and busca['counts']['all'] == 2


def test_bulk_archive_na_aba_todos_mistura_cliente_e_contato():
    seed_tres()
    with db() as c:
        ids = [r[0] for r in c.execute('SELECT id FROM customers ORDER BY id')]
    with admin() as client:
        r = client.post('/api/ui/customers/bulk-archive',
                        json=dict(ids=ids, segment='all', archived=True, confirmed=True))
        assert r.status_code == 200 and r.json()['changed'] == 3
        assert client.get('/api/ui/list/customers').json()['total'] == 0
        r = client.post('/api/ui/customers/bulk-archive',
                        json=dict(ids=ids, segment='all', archived=False, confirmed=True))
        assert r.status_code == 200
        assert client.get('/api/ui/list/customers').json()['total'] == 3
