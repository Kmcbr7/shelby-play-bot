import time
from fastapi.testclient import TestClient
from app.main import app
from app.db import db,setting
from app.security import hash_password,decrypt
from app.config import WORKER_TOKEN


def admin(client):
    with db() as c:
        c.execute('INSERT INTO admins(email,password) VALUES(?,?)',('owner@example.com',hash_password('password-long-enough')))
    client.post('/auth/login',headers={'Origin':'http://testserver'},json={'email':'owner@example.com','password':'password-long-enough'})
    return {'Origin':'http://testserver','X-CSRF-Token':client.get('/api/session').json()['csrf']}


def test_channel_auth_commands_and_disconnect_persistence():
    with TestClient(app) as client:
        worker={'Authorization':'Bearer '+WORKER_TOKEN}
        assert client.get('/internal/channels/telegram').status_code==401
        h=admin(client)
        assert client.post('/api/connections/whatsapp/action',json={'action':'connect'}).status_code==403
        assert client.post('/api/connections/whatsapp/action',headers=h,json={'action':'connect'}).status_code==409
        client.post('/internal/connection',headers=worker,json={'channel':'whatsapp','status':'connected','identity':'5511999999999'})
        assert client.post('/api/connections/whatsapp/action',headers=h,json={'action':'connect'}).status_code==409
        cmd=client.post('/api/connections/whatsapp/action',headers=h,json={'action':'disconnect'}).json()['id']
        assert client.get('/internal/channels/whatsapp',headers=worker).json()['enabled'] is False
        assert client.post('/api/connections/whatsapp/action',headers=h,json={'action':'refresh'}).status_code==409
        assert client.get('/internal/commands/whatsapp',headers=worker).json()==[{'id':cmd,'action':'disconnect'}]
        assert client.get('/internal/commands/whatsapp',headers=worker).json()==[]
        client.post(f'/internal/commands/whatsapp/{cmd}/ack',headers=worker,json={'success':True,'message':'Desconectado'})
        assert client.get('/api/connections/whatsapp/qr').json()['command']['status']=='done'
        assert client.get('/api/connections/invalid/qr').status_code==404


def test_qr_expiry_not_extended_by_heartbeat():
    with TestClient(app) as client:
        admin(client)
        worker={'Authorization':'Bearer '+WORKER_TOKEN}
        data={'channel':'whatsapp','status':'qr_required','qr':'data:image/png;base64,abc','qr_created':time.time()}
        client.post('/internal/connection',headers=worker,json=data)
        assert client.get('/api/connections/whatsapp/qr').json()['qr']
        data['qr_created']=time.time()-46
        client.post('/internal/connection',headers=worker,json=data)
        assert client.get('/api/connections/whatsapp/qr').json()['qr']==''
        data['qr_created']=time.time();data['status']='connected'
        client.post('/internal/connection',headers=worker,json=data)
        assert client.get('/api/connections/whatsapp/qr').json()['qr']==''
        with db() as c:
            c.execute('UPDATE connections SET updated=?',(time.time()-91,))
        assert client.get('/api/connections/whatsapp/qr').json()['worker_online'] is False


def test_telegram_token_encrypted_and_not_returned_to_panel():
    token='123456789:'+('A'*35)
    with TestClient(app) as client:
        h=admin(client)
        assert client.put('/api/connections/telegram/config',headers=h,json={'token':'invalid-value-at-least20'}).status_code==422
        assert client.put('/api/connections/telegram/config',headers=h,json={'token':token}).status_code==200
        with db() as c:
            stored=setting(c,'telegram_token')
            assert stored!=token and decrypt(stored)==token
        assert token not in client.get('/api/connections/telegram/qr').text
        assert token not in client.get('/api/config/settings').text
        assert client.get('/internal/channels/telegram',headers={'Authorization':'Bearer '+WORKER_TOKEN}).json()['token']==token


def test_migration_preserves_legacy_connection_and_channel_control():
    from app.db import init_db
    with db() as c:
        c.execute('DROP TABLE connections')
        c.execute("CREATE TABLE connections(channel TEXT PRIMARY KEY,status TEXT,qr TEXT DEFAULT '',updated REAL)")
        c.execute('INSERT INTO connections VALUES(?,?,?,?)',('whatsapp','connected','',time.time()))
        c.execute("UPDATE channel_controls SET enabled=0 WHERE channel='telegram'")
    init_db()
    with db() as c:
        row=c.execute('SELECT * FROM connections').fetchone()
        assert row['status']=='connected' and row['qr_created']==0
        assert c.execute("SELECT enabled FROM channel_controls WHERE channel='telegram'").fetchone()['enabled']==0


def test_attendance_pause_resume_and_reset_for_both_channels():
    with TestClient(app) as client:
        h=admin(client)
        worker={'Authorization':'Bearer '+WORKER_TOKEN}
        for channel in ('whatsapp','telegram'):
            client.post('/internal/connection',headers=worker,json={'channel':channel,'status':'connected'})
            for action in ('pause','resume','reset'):
                response=client.post(f'/api/connections/{channel}/action',headers=h,json={'action':action})
                assert response.status_code==200
                config=client.get(f'/internal/channels/{channel}',headers=worker).json()
                if action=='pause':
                    assert config['enabled'] and not config['attendance']
                    assert client.get(f'/internal/outbox/{channel}',headers=worker).json()==[]
                elif action=='resume':
                    assert config['enabled'] and config['attendance']
                else:
                    assert not config['enabled']
                cmd=client.get(f'/internal/commands/{channel}',headers=worker).json()[0]
                client.post(f'/internal/commands/{channel}/{cmd["id"]}/ack',headers=worker,json={'success':True})
