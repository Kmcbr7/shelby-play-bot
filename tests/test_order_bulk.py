import time
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import db,init_db
from test_panel_v2 import admin,seed

URL='/api/ui/orders/bulk-archive'

def setup_orders():
    customer,_=seed()
    with db() as c:
        return {status:c.execute('INSERT INTO orders(customer_id,channel,peer,amount,status,proof,created) VALUES(?,"whatsapp","qa-peer",5000,?,"saved-proof",?)',(customer,status,time.time())).lastrowid for status in ['cancelled','fulfilled','paid','review','awaiting_payment']}

def test_archiving_orders_preserves_revenue_customer_proofs_and_trials():
    ids=setup_orders()
    with db() as c:
        customer=c.execute('SELECT customer_id FROM orders WHERE id=?',(ids['cancelled'],)).fetchone()[0]
        c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,"family","expired",?)',(customer,time.time()))
    with admin() as client:
        revenue=client.get('/api/ui/overview').json()['revenue']
        body={'ids':[ids['cancelled'],ids['fulfilled']],'archived':True,'confirmed':True}
        assert client.post(URL,json=body).json()['changed']==2
        assert client.get('/api/ui/list/orders?status=archived').json()['total']==2
        assert ids['cancelled'] not in [r['id'] for r in client.get('/api/ui/list/orders').json()['items']]
        assert client.get('/api/ui/list/orders?status=cancelled').json()['total']==0
        assert client.get('/api/ui/overview').json()['revenue']==revenue
        assert client.get(f'/api/ui/order/{ids["fulfilled"]}').json()['proof']=='saved-proof'
        init_db() # Migration is repeatable and keeps archived records.
        with db() as c:
            assert c.execute('SELECT ever_client FROM customers WHERE id=?',(customer,)).fetchone()[0]==1
            assert c.execute('SELECT count(*) FROM trials WHERE customer_id=?',(customer,)).fetchone()[0]==1
            assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
        body['archived']=False
        assert client.post(URL,json=body).status_code==200
        assert client.get('/api/ui/list/orders?status=cancelled').json()['total']==1
        assert client.get('/api/ui/list/orders?status=archived').json()['total']==0

@pytest.mark.parametrize('status',['paid','review','awaiting_payment'])
def test_pending_orders_cannot_be_hidden_even_in_mixed_batch(status):
    ids=setup_orders()
    with admin() as client:
        assert client.post(URL,json={'ids':[ids['cancelled'],ids[status]],'archived':True,'confirmed':True}).status_code==409
        with db() as c:assert c.execute('SELECT sum(archived) FROM orders').fetchone()[0]==0

def test_order_bulk_invalid_stale_or_unauthenticated_requests():
    ids=setup_orders()
    body={'ids':[ids['cancelled']],'archived':True,'confirmed':True}
    with TestClient(app) as client:assert client.post(URL,headers={'Origin':'http://testserver'},json=body).status_code==401
    with admin() as client:
        for patch in [{'ids':[]},{'ids':[True]},{'ids':[1,1]},{'ids':list(range(1,27))},{'archived':'true'},{'confirmed':False}]:
            assert client.post(URL,json={**body,**patch}).status_code==422
        assert client.post(URL,json={**body,'ids':[ids['cancelled'],999999]}).status_code==409
        assert client.post(URL,json=body).status_code==200
        assert client.post(URL,json=body).status_code==409
        client.headers.pop('X-CSRF-Token')
        assert client.post(URL,json={**body,'archived':False}).status_code==403
