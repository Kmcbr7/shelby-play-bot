import json

from app import notifications, support_ai
from app.db import db
from app.flow import handle
from app.security import encrypt

MASTER_PEER = '6836882463'


def _ai_on(c):
    c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_enabled','true')")
    c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_provider','gemini')")
    c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_model','')")
    c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_key',?)", (encrypt('mock-key'),))


def _master(c):
    c.execute("INSERT OR REPLACE INTO settings VALUES('master_enabled','true')")
    c.execute("INSERT OR REPLACE INTO settings VALUES('master_telegram_ids',?)", (MASTER_PEER,))
    c.execute("INSERT OR REPLACE INTO settings VALUES('master_whatsapp_phones','5511999990001')")


def _ev(c, n, text='', action=''):
    return handle(c, dict(channel='telegram', peer=MASTER_PEER, event_id=f'master-ia:{n}',
                          name='Dono', text=text, action=action))


def test_master_tambem_entra_na_ia_no_tirar_duvidas():
    """Causa da foto: ai_on desligava a IA para o Master, então abria chamado direto."""
    with db() as c:
        _ai_on(c)
        _master(c)
        _ev(c, 1, action='home')
        _ev(c, 2, action='products')
        _ev(c, 3, action='faq:products')
        out = [r[0] for r in c.execute(
            "SELECT payload FROM outbox WHERE channel='telegram' AND peer=? ORDER BY id", (MASTER_PEER,))]
        assert any('tento resolver na hora' in p for p in out)
        result = _ev(c, 4, text='Como receberei meu produto?')
        assert result and result.get('support_ai')
        assert c.execute('SELECT COUNT(*) FROM tickets').fetchone()[0] == 0
        state = json.loads(c.execute(
            'SELECT state FROM conversations WHERE peer=?', (MASTER_PEER,)).fetchone()[0])
        assert state.get('await') == 'ai_pending' and state.get('support_path')


def test_status_e_teste_ia_sem_chave_ou_desligada():
    with db() as c:
        st = support_ai.status(c)
        assert not st['enabled'] and 'desligada' in st['warning']
        r = support_ai.test_connection(c)
        assert not r['ok'] and 'desligada' in r['message']
        c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_enabled','true')")
        c.execute("INSERT OR REPLACE INTO settings VALUES('support_ai_provider','gemini')")
        st = support_ai.status(c)
        assert not st['enabled'] and 'chave' in st['warning'].lower()
        r = support_ai.test_connection(c)
        assert not r['ok'] and 'chave' in r['message'].lower()


def _mock_client(monkeypatch, status_code=200, content='OK'):
    captured = {}

    class Response:
        def __init__(self):
            self.status_code = status_code

        def raise_for_status(self):
            if status_code >= 400:
                import httpx
                raise httpx.HTTPStatusError('erro', request=None, response=self)

        def json(self):
            return {'choices': [{'message': {'content': content}}]}

    class Client:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, headers=None, json=None):
            captured.update(url=url, headers=headers, body=json)
            return Response()

    monkeypatch.setattr('app.support_ai.httpx.Client', Client)
    return captured


def test_teste_ia_sucesso_gemini_modelo_padrao_sem_expor_chave(monkeypatch):
    captured = _mock_client(monkeypatch)
    with db() as c:
        _ai_on(c)
        r = support_ai.test_connection(c)
    assert r['ok'] and 'IA funcionando' in r['message']
    assert captured['body']['model'] == support_ai.PROVIDERS['gemini']['model']
    assert 'mock-key' not in r['message']


def test_teste_ia_chave_recusada_mensagem_clara(monkeypatch):
    _mock_client(monkeypatch, status_code=401)
    with db() as c:
        _ai_on(c)
        r = support_ai.test_connection(c)
    assert not r['ok'] and 'Chave recusada' in r['message'] and 'mock-key' not in r['message']


def _ticket(c):
    cid = c.execute(
        "INSERT INTO customers(phone,name,ever_client) VALUES('5511999990000','João Silva',0)").lastrowid
    tid = c.execute(
        "INSERT INTO tickets(customer_id,channel,peer,category,summary,brief,created,offline,notice_pending)"
        " VALUES(?,?,?,?,?,?,?,?,?)",
        (cid, 'telegram', '123456789', 'Dúvidas · Produtos',
         'Cliente perguntou como recebe o produto', 'Como receberei meu produto?', 1, 0, 0)).lastrowid
    return tid


def _outbox(c):
    return [(r[0], r[1], r[2]) for r in c.execute(
        'SELECT channel,peer,payload FROM outbox ORDER BY id')]


def test_aviso_dono_telegram_mesmo_com_whatsapp_desconectado():
    with db() as c:
        _master(c)
        c.execute("INSERT OR REPLACE INTO connections(channel,status,identity,updated)"
                  " VALUES('whatsapp','offline','',0)")
        tid = _ticket(c)
        notifications.notify_ticket(c, tid)
        out = _outbox(c)
    # WhatsApp desconectado: aviso fica na fila para o Master, sem se perder.
    assert [o[0] for o in out] == ['telegram', 'whatsapp']
    assert out[0][1] == MASTER_PEER
    text = out[0][2]
    for trecho in ['João Silva', 'Como receberei meu produto?', 'Resumo:', 'Painel:',
                   f'#resolver {tid}', f'#assumir {tid}']:
        assert trecho in text


def test_aviso_dono_telegram_e_whatsapp_conectado():
    with db() as c:
        _master(c)
        c.execute("INSERT OR REPLACE INTO connections(channel,status,identity,updated)"
                  " VALUES('whatsapp','connected','5511999990002',0)")
        tid = _ticket(c)
        notifications.notify_ticket(c, tid)
        out = _outbox(c)
    channels = sorted(o[0] for o in out)
    assert channels == ['telegram', 'whatsapp', 'whatsapp'] or channels == ['telegram', 'whatsapp']
    assert any(o[0] == 'telegram' and o[1] == MASTER_PEER for o in out)
    assert any(o[0] == 'whatsapp' and o[1] == '5511999990001@c.us' for o in out)
