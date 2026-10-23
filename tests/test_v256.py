"""v2.5.6: conectar WhatsApp por código de pareamento (além do QR Code)."""
import time
from fastapi.testclient import TestClient
from app.main import app
from app.config import WORKER_TOKEN
from tests.test_connections import admin

W={'Authorization':'Bearer '+WORKER_TOKEN}

def online(client,status='qr_required'):
    client.post('/internal/connection',headers=W,json={'channel':'whatsapp','status':status})

def test_pair_command_carries_phone_to_worker():
    with TestClient(app) as client:
        h=admin(client);online(client)
        r=client.post('/api/connections/whatsapp/action',headers=h,json={'action':'pair','phone':'+55 (62) 99999-8888'})
        assert r.status_code==200
        cmd=client.get('/internal/commands/whatsapp',headers=W).json()
        assert cmd==[{'id':r.json()['id'],'action':'pair','phone':'5562999998888'}]

def test_pair_rejects_invalid_phone_and_telegram():
    with TestClient(app) as client:
        h=admin(client);online(client)
        assert client.post('/api/connections/whatsapp/action',headers=h,json={'action':'pair','phone':'123'}).status_code==422
        assert client.post('/api/connections/whatsapp/action',headers=h,json={'action':'pair'}).status_code==422
        assert client.post('/api/connections/telegram/action',headers=h,json={'action':'pair','phone':'5562999998888'}).status_code==400

def test_pair_blocked_when_connected():
    with TestClient(app) as client:
        h=admin(client);online(client,'connected')
        assert client.post('/api/connections/whatsapp/action',headers=h,json={'action':'pair','phone':'5562999998888'}).status_code==409

def test_pair_code_shown_and_expires():
    with TestClient(app) as client:
        admin(client)
        client.post('/internal/connection',headers=W,json={'channel':'whatsapp','status':'code_required','pair_code':'ABCD-1234','pair_created':time.time()})
        r=client.get('/api/connections/whatsapp/qr').json()
        assert r['pair_code']=='ABCD-1234' and r['pair_expires']>time.time() and r['qr']==''
        client.post('/internal/connection',headers=W,json={'channel':'whatsapp','status':'code_required','pair_code':'ABCD-1234','pair_created':time.time()-200})
        assert client.get('/api/connections/whatsapp/qr').json()['pair_code']==''
        client.post('/internal/connection',headers=W,json={'channel':'whatsapp','status':'connected','pair_code':'ABCD-1234','pair_created':time.time()})
        assert client.get('/api/connections/whatsapp/qr').json()['pair_code']==''

def test_worker_rejects_malformed_pair_code():
    with TestClient(app) as client:
        r=client.post('/internal/connection',headers=W,json={'channel':'whatsapp','status':'code_required','pair_code':'<script>'})
        assert r.status_code==422

def test_version():
    with TestClient(app) as client:
        assert client.get('/health').json()['version']=='2.5.6'
