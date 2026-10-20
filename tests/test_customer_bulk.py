import time
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import db
from test_panel_v2 import admin,seed

URL='/api/ui/customers/bulk-archive'

def payload(ids,**extra):
    return dict(ids=ids,segment='contacts',archived=True,confirmed=True,**extra)

def test_bulk_archive_restore_preserves_history_and_separates_clients():
    a,b=seed()
    with db() as c:
        second=c.execute('INSERT INTO customers(name,phone) VALUES("Outro contato","5511987654321")').lastrowid
        c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,"family","expired",?)',(b,time.time()))
        c.execute('INSERT INTO identities VALUES("telegram","bulk-peer",?)',(b,))
        c.execute('INSERT INTO marketing_consents(customer_id,channel,status,source,updated) VALUES(?,"telegram","opted_in","Autorizou",?)',(b,time.time()))
    with admin() as client:
        r=client.post(URL,json=payload([b,second]));assert r.status_code==200 and r.json()['changed']==2
        assert client.get('/api/ui/list/customers?segment=contacts').json()['total']==0
        assert client.get('/api/ui/list/customers?segment=contacts&status=archived').json()['total']==2
        with db() as c:
            assert c.execute('SELECT archived FROM customers WHERE id=?',(a,)).fetchone()[0]==0
            assert c.execute('SELECT count(*) FROM trials WHERE customer_id=?',(b,)).fetchone()[0]==1
            assert c.execute('SELECT customer_id FROM identities WHERE peer="bulk-peer"').fetchone()[0]==b
            assert c.execute('SELECT status FROM marketing_consents WHERE customer_id=?',(b,)).fetchone()[0]=='opted_out'
        body=payload([b,second]);body['archived']=False
        assert client.post(URL,json=body).status_code==200
        assert client.get('/api/ui/list/customers?segment=contacts').json()['total']==2
        with db() as c:
            assert c.execute('SELECT status FROM marketing_consents WHERE customer_id=?',(b,)).fetchone()[0]=='opted_out'
            assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
        body=payload([a]);body['segment']='clients'
        assert client.post(URL,json=body).status_code==200
        with db() as c:assert c.execute('SELECT ever_client FROM customers WHERE id=?',(a,)).fetchone()[0]==1

@pytest.mark.parametrize('patch',[
    {'ids':[]},{'ids':[True]},{'ids':['2']},{'ids':[-1]},
    {'ids':list(range(1,27))},{'confirmed':False},{'archived':'true'},
    {'segment':'all'}, {'ids':[1,1]},
])
def test_bulk_rejects_invalid_requests_without_mutation(patch):
    a,b=seed()
    with admin() as client:
        body=payload([b]);body.update(patch)
        assert client.post(URL,json=body).status_code==422
        with db() as c:assert c.execute('SELECT sum(archived) FROM customers').fetchone()[0]==0

def test_bulk_stale_selection_is_atomic_and_requires_admin_csrf():
    a,b=seed()
    with TestClient(app) as client:assert client.post(URL,headers={'Origin':'http://testserver'},json=payload([b])).status_code==401
    with admin() as client:
        for ids in ([b,a],[b,999999]):
            assert client.post(URL,json=payload(ids)).status_code==409
            with db() as c:assert c.execute('SELECT archived FROM customers WHERE id=?',(b,)).fetchone()[0]==0
        assert client.post(URL,json=payload([b])).status_code==200
        assert client.post(URL,json=payload([b])).status_code==409
        client.headers.pop('X-CSRF-Token')
        body=payload([b]);body['archived']=False
        assert client.post(URL,json=body).status_code==403
