from fastapi.testclient import TestClient
from app.main import app
from app.db import db
from app.security import verify_password,hash_password
from test_panel_v2 import admin


def test_profile_is_private_and_can_update_own_name():
    with TestClient(app) as outsider:
        assert outsider.get('/api/profile').status_code==401
    with admin() as client:
        p=client.get('/api/profile')
        assert p.status_code==200 and p.headers['cache-control']=='no-store'
        assert 'password' not in p.text and 'csrf' not in p.text
        assert client.put('/api/profile',json={'name':'Shelby Master','email':'ui@example.com'}).status_code==200
        assert client.get('/api/profile').json()['name']=='Shelby Master'
        assert client.put('/api/profile',json={'name':'Shelby Master','email':'new@example.com'}).status_code==403
        assert client.put('/api/profile',json={'name':'Shelby Master','email':'new@example.com','current_password':'test-password-ui'}).status_code==200
        assert client.get('/api/profile').json()['email']=='new@example.com'
        client.headers.pop('X-CSRF-Token')
        assert client.put('/api/profile',json={'name':'Outra pessoa','email':'new@example.com'}).status_code==403


def test_password_change_requires_current_password_and_keeps_only_current_session():
    with admin() as client:
        with TestClient(app) as other:
            assert other.post('/auth/login',headers={'Origin':'http://testserver'},json={'email':'ui@example.com','password':'test-password-ui'}).status_code==200
            assert other.get('/api/profile').status_code==200
            path='/api/profile/password'
            body={'current_password':'wrong-password','new_password':'new-test-password-123','confirm_password':'new-test-password-123'}
            assert client.put(path,json=body).status_code==403
            body['current_password']='test-password-ui';body['confirm_password']='another-password-123'
            assert client.put(path,json=body).status_code==422
            body['confirm_password']=body['new_password']
            assert client.put(path,json=body).status_code==200
            assert client.get('/api/profile').status_code==200
            assert other.get('/api/profile').status_code==401
        with db() as c:
            stored=c.execute('SELECT password FROM admins').fetchone()[0]
            assert verify_password(body['new_password'],stored) and stored!=body['new_password']
            assert body['new_password'] not in str([tuple(a) for a in c.execute('SELECT * FROM audit')])


def test_profile_email_collision_and_extra_id_cannot_update_other_admin():
    with admin() as client:
        with db() as c:
            other=c.execute('INSERT INTO admins(email,password,display_name) VALUES(?,?,?)',('other@example.com',hash_password('other-password-123'),'Outro administrador')).lastrowid
        assert client.put('/api/profile',json={'name':'Nome próprio','email':'other@example.com','current_password':'test-password-ui'}).status_code==409
        assert client.put('/api/profile',json={'id':other,'name':'Nome próprio','email':'ui@example.com'}).status_code==200
        with db() as c:assert c.execute('SELECT display_name FROM admins WHERE id=?',(other,)).fetchone()[0]=='Outro administrador'


def test_profile_avatar_choice_is_saved():
    with admin() as client:
        assert client.get('/api/profile').json()['avatar']=='homem1'
        for avatar in ('homem1','mulher1','mulher2','homem2'):
            assert client.put('/api/profile',json={'name':'Shelby Master','email':'ui@example.com','avatar':avatar}).status_code==200
            assert client.get('/api/profile').json()['avatar']==avatar
        for legacy in ('robot','man','woman','emoji'):
            assert client.put('/api/profile',json={'name':'Shelby Master','email':'ui@example.com','avatar':legacy}).status_code==422


def test_profile_avatar_legacy_values_are_migrated():
    from app.db import init_db
    with admin() as client:
        for legacy,expected in [('robot','homem1'),('man','homem1'),('woman','mulher1'),(None,'homem1'),('desconhecido','homem1')]:
            with db() as c:c.execute('UPDATE admins SET avatar=?',(legacy,))
            init_db()
            assert client.get('/api/profile').json()['avatar']==expected
