import json
from app.db import db
from app.flow import AUTOMATION, HOME, PC_MAINTENANCE, SERVICES, handle

PHONE='5511977774444'; _serial=0
def step(c,action=''):
    global _serial; _serial+=1; peer=PHONE+'@c.us'
    handle(c,dict(channel='whatsapp',peer=peer,event_id=f'menu:{_serial}',verified_phone=PHONE,name='Maria Silva',action=action,text=''))
    row=c.execute('SELECT payload FROM outbox WHERE channel=? AND peer=? ORDER BY id DESC',('whatsapp',peer)).fetchone()
    return json.loads(row[0])

def test_menu_aprovado():
    assert dict(HOME)['products']=='🛍️ Produtos'
    assert 'group_robots' not in dict(SERVICES)
    assert dict(SERVICES)['pc_maintenance']=='🔧 Assistência Técnica'
    assert dict(AUTOMATION)['group_robots']=='👑 Bot Gestor'
    labels=[label for key,label in PC_MAINTENANCE if key.startswith('svc_')]
    assert labels==['🖥️ Computador','💻 Notebook','📦 TV Box','📺 TV']

def test_assistencia_tecnica_formulario_por_aparelho():
    with db() as c:
        step(c,'home'); p=step(c,'services')
        assert dict(p['options'])['pc_maintenance']=='🔧 Assistência Técnica'
        p=step(c,'pc_maintenance')
        for key in ['svc_pc_maintenance:computer','svc_pc_maintenance:notebook','svc_pc_maintenance:tvbox','svc_pc_maintenance:tv']:
            assert key in dict(p['options'])
        assert 'faq:pc_maintenance' in dict(p['options'])
        p=step(c,'svc_pc_maintenance:tvbox')
        assert 'formulário' in p['text'] and 'Marca e modelo' in p['text']
        assert 'faq:svc_pc_maintenance:tvbox' in dict(p['options'])
        assert dict(p['options'])['pc_maintenance']=='↩️ Assistência Técnica'
