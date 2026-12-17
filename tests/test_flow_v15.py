import json
import time
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from app.db import db
from app.flow import handle
from app.security import encrypt

PHONE='5511987654321'
PEER=PHONE+'@c.us'
counter=0

def call(c,action='',text='',channel='whatsapp',peer=PEER,phone=PHONE):
    global counter
    counter+=1
    result=handle(c,{'channel':channel,'peer':peer,'event_id':'new:'+str(counter),'action':action,'text':text,'verified_phone':phone,'name':'Teste'})
    row=c.execute('SELECT payload FROM outbox WHERE channel=? AND peer=? ORDER BY id DESC LIMIT 1',(channel,peer)).fetchone()
    return result,json.loads(row['payload']) if row else None

def select_plan(c):
    call(c,'tier:Start')
    call(c,'period:30')

def profile(c):
    call(c,'',text='teste@example.com')
    return call(c,'profile_confirm')

def test_about_only_back_and_direct_test_on_home():
    with db() as c:
        _,p=call(c,'about')
        assert [o[0] for o in p['options']]==['home']
        assert 'grupo de suporte' in p['text'] and 'Domingo' in p['text']
        _,p=call(c,'home')
        assert [o[0] for o in p['options']]==['products','services','client_area','support']

def test_summary_direct_choices_and_device_sequence():
    with db() as c:
        c.execute("UPDATE settings SET value='true' WHERE key='trials_enabled'")
        c.execute("INSERT OR REPLACE INTO settings VALUES('trial_url_iptv_p2p','mock-configured')")
        _,p=call(c,'tier:Start');assert '1 dispositivo' in p['text']
        _,p=call(c,'period:30');assert 'R$ 35,00' in p['text']
        assert [x[0] for x in p['options']]==['contract','trial','plans','home']
        _,p=call(c,'trial');assert [x[0] for x in p['options']][:4]==['trialdevice:tv','trialdevice:mobile','trialdevice:box','trialdevice:computer']
        call(c,'trialdevice:tv');call(c,'brand:Samsung')
        _,p=call(c,'have_app');assert any(x[0]=='other_app' for x in p['options'])

def test_full_trial_flow_and_global_one_time_guard():
    with db() as c:
        c.execute("INSERT INTO apps(name,price,validity,brands,instructions,active,license_type) VALUES('TesteApp',0,'Gratuito','Samsung','Use usuário e senha',1,'free')")
        aid=c.execute('SELECT max(id) FROM apps').fetchone()[0]
        c.execute("UPDATE settings SET value='true' WHERE key='trials_enabled'")
        c.execute("INSERT OR REPLACE INTO settings VALUES('trial_url_family','mock-configured')")
        select_plan(c);call(c,'trial');call(c,'trialdevice:tv');call(c,'brand:Samsung');call(c,'install_app');call(c,'trialapp:'+str(aid))
        _,p=call(c,'app_ready');assert [x[0] for x in p['options'] if x[0].startswith('test:')]==['test:family']
        call(c,'test:family');r,_=profile(c)
        assert isinstance(r,tuple)
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==0
        r,_=call(c,'generate_trial');assert r is None
        # Outro canal, mesma identidade verificada, não libera teste.
        call(c,'tier:Start',channel='telegram',peer='123')
        call(c,'period:30',channel='telegram',peer='123')
        _,p=call(c,'period:30',channel='telegram',peer='123')
        assert 'trial' not in [x[0] for x in p['options']]

def test_clients_renew_and_change_goes_to_human():
    with db() as c:
        call(c,'home');c.execute("UPDATE customers SET ever_client=1,plan='Start',expires='2027-01-01',devices=1")
        _,p=call(c,'renew');assert [x[0] for x in p['options']]==['renew_current','change_plan','support:human','home']
        call(c,'renew_current');_,p=call(c,'period:30')
        assert 'trial' not in [x[0] for x in p['options']]
        call(c,'change_plan');call(c,'',text='Quero Family')
        assert c.execute('SELECT paused FROM conversations').fetchone()[0]==1
        assert c.execute('SELECT category FROM tickets').fetchone()[0]=='Troca de plano'

def test_expired_trial_routes_to_contract_without_ai():
    with db() as c:
        call(c,'home')
        cid=c.execute('SELECT id FROM customers').fetchone()[0]
        expires=(datetime.now(ZoneInfo('America/Sao_Paulo'))-timedelta(hours=1)).isoformat()
        c.execute('INSERT INTO trials(customer_id,kind,status,created,expires) VALUES(?,"family","generated",?,?)',(cid,time.time(),expires))
        r,p=call(c,'support:access')
        assert r is None and 'Seu teste terminou' in p['text']
        assert p['options'][0][0]=='plans'

def test_notification_and_no_media_outside_proof():
    with db() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES('admin_telegram_peer','123456')")
        _,p=call(c,'no_store')
        # Botão de ajuda não chama IA nem humano: pede a descrição primeiro.
        assert 'Descreva por texto' in p['text']
        assert not c.execute('SELECT 1 FROM outbox WHERE peer="123456"').fetchone()
        assert c.execute('SELECT paused FROM conversations').fetchone()[0]==0

def test_unknown_prices_never_generate_zero_order():
    with db() as c:
        call(c,'tier:Family');call(c,'count:4');_,p=call(c,'period:365')
        assert 'cotação' in p['text']
        assert not c.execute('SELECT 1 FROM orders').fetchone()

def test_unverified_telegram_cannot_claim_other_phone_by_text():
    with db() as c:
        c.execute("UPDATE settings SET value='true' WHERE key='trials_enabled'")
        c.execute("INSERT OR REPLACE INTO settings VALUES('trial_url_iptv_p2p','mock-configured')")
        call(c,'tier:Start',channel='telegram',peer='999',phone=None)
        call(c,'period:30',channel='telegram',peer='999',phone=None)
        _,p=call(c,'trial',channel='telegram',peer='999',phone=None)
        assert p['request_contact']
        call(c,'',text=PHONE,channel='telegram',peer='999',phone=None)
        identity=c.execute('SELECT customer_id FROM identities WHERE peer="999"').fetchone()
        assert identity
        assert c.execute('SELECT phone FROM customers WHERE id=?',(identity['customer_id'],)).fetchone()['phone'] is None
        assert not c.execute('SELECT 1 FROM trials WHERE customer_id=?',(identity['customer_id'],)).fetchone()

def test_activation_catalog_dynamic_and_confirmation_flow():
    with db() as c:
        c.execute("INSERT INTO apps(name,price,validity,brands,instructions,active,license_type) VALUES('Duplex Pro',1600,'12 meses','Samsung','Licença independente',1,'paid')")
        c.execute("INSERT INTO apps(name,price,validity,brands,instructions,active,license_type) VALUES('Oculto',1500,'12 meses','','',0,'paid')")
        c.execute("INSERT INTO apps(name,price,validity,brands,instructions,active,license_type) VALUES('Gratis',0,'3 horas','','',1,'free')")
        aid=c.execute("SELECT id FROM apps WHERE name='Duplex Pro'").fetchone()[0]
        _,p=call(c,'apps')
        assert [x[0] for x in p['options']]==[f'app:{aid}','faq:apps','home']
        for action in ('apps_list','apps_owned','apps_recommend'):
            _,p=call(c,action)
            assert [x[0] for x in p['options']][0]==f'app:{aid}'
            assert 'R$ 16,00' in p['options'][0][1]
            assert not any('Oculto' in x[1] or 'Gratis' in x[1] for x in p['options'])
        _,p=call(c,f'app:{aid}')
        assert '12 meses' in p['text']
        assert [x[0] for x in p['options']][:3]==['app_contract','faq:app','apps_list']
        _,p=call(c,'app_contract')
        assert p is not None


def test_telegram_auto_identifies_customer_without_phone_for_app_and_contract():
    with db() as c:
        c.execute("INSERT INTO apps(name,price,validity,brands,instructions,active,license_type) VALUES('BOB PLAYER',1500,'12 meses','','',1,'paid')")
        appid=c.execute('SELECT id FROM apps WHERE name="BOB PLAYER"').fetchone()['id']
        _,p=call(c,'app:'+str(appid),channel='telegram',peer='998',phone=None)
        assert 'BOB PLAYER' in p['text']
        _,p=call(c,'app_contract',channel='telegram',peer='998',phone=None)
        assert not p['request_contact'] and 'Qual é o seu nome?' not in p['text']
        assert 'MAC' in p['text']
        _,p=call(c,'',text='MAC 00:11:22:33:44:55',channel='telegram',peer='998',phone=None)
        assert 'telefone de contato' in p['text']
        _,p=call(c,'',text='5511987654321',channel='telegram',peer='998',phone=None)
        assert 'e-mail' in p['text']
        cid=c.execute('SELECT customer_id FROM identities WHERE channel="telegram" AND peer="998"').fetchone()['customer_id']
        assert c.execute('SELECT phone FROM customers WHERE id=?',(cid,)).fetchone()['phone'] is None

def test_verified_phone_relinks_telegram_to_existing_customer_and_blocks_repeat_trial():
    with db() as c:
        _,p=call(c,'home',channel='telegram',peer='997',phone=None)
        assert not p['request_contact']
        c.execute('INSERT INTO customers(phone,name,ever_client) VALUES(?,?,1)',('5511999999999','Antigo'))
        _,p=call(c,'trial',channel='telegram',peer='997',phone='5511999999999')
        assert not p['request_contact']
        cid=c.execute('SELECT customer_id FROM identities WHERE peer="997"').fetchone()['customer_id']
        assert c.execute('SELECT ever_client FROM customers WHERE id=?',(cid,)).fetchone()['ever_client']==1


def test_animated_welcome_only_on_opening_and_keeps_menu_and_trial_rules():
    with db() as c:
        call(c,'home',channel='telegram',peer='12345')
        payloads=[json.loads(r[0]) for r in c.execute('SELECT payload FROM outbox ORDER BY id')]
        assert payloads[0]['media']=='welcome' and payloads[1]['options'][0][0]=='products'
        lines=payloads[1]['text'].splitlines()
        assert lines[0].split(' ')[0] in ('🌌','☀️','🌤️','🌙') and lines[0].endswith('Teste!')
        assert lines[1]=='🤖 Sou o Shelby, assistente virtual da Shelby Systems.'
        # v2.5.4: uma linha de apresentação da Shelby Systems no lugar do botão "Conhecer".
        assert lines[2].startswith('🚀') and lines[3]=='' and lines[4]=='Como posso ajudar?'
        assert len(payloads[0]['media_id'])==32
        call(c,'about',channel='telegram',peer='12345');call(c,'home',channel='telegram',peer='12345');call(c,'home',channel='telegram',peer='12345')
        media=[json.loads(r[0]) for r in c.execute('SELECT payload FROM outbox') if json.loads(r[0]).get('media')]
        assert len(media)==1
        # Outra abertura após inatividade pode receber nova saudação.
        c.execute('UPDATE conversations SET last_seen=?',(time.time()-601,))
        call(c,'home',channel='telegram',peer='12345')
        media=[json.loads(r[0]) for r in c.execute('SELECT payload FROM outbox') if json.loads(r[0]).get('media')]
        assert len(media)==2 and media[0]['media_id']!=media[1]['media_id']
        # Pausa humana continua impedindo a automação.
        c.execute('UPDATE conversations SET paused=1,last_seen=?',(time.time()-601,))
        call(c,'home',channel='telegram',peer='12345')
        assert sum(json.loads(r[0]).get('media')=='welcome' for r in c.execute('SELECT payload FROM outbox'))==2
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==0


def test_whatsapp_keeps_text_menu_without_animation_even_after_inactivity():
    with db() as c:
        for _ in range(2):
            call(c,'home')
            c.execute('UPDATE conversations SET last_seen=?',(time.time()-601,))
        payloads=[json.loads(r[0]) for r in c.execute('SELECT payload FROM outbox')]
        assert len(payloads)==2 and all('media' not in p and p['options'][0][0]=='products' for p in payloads)
        assert all(p['text'].splitlines()[1]=='🤖 Sou o Shelby, assistente virtual da Shelby Systems.' for p in payloads)


@__import__('pytest').mark.parametrize('channel,peer',[('whatsapp',PEER),('telegram','2026')])
def test_summary_choice_then_explicit_contract_then_profile_then_pix(channel,peer):
    with db() as c:
        c.execute("UPDATE settings SET value='true' WHERE key='trials_enabled'")
        c.execute("INSERT OR REPLACE INTO settings VALUES('trial_url_iptv_p2p','mock-configured')")
        def step(action):return call(c,action,channel=channel,peer=peer)
        step('home');step('plans');step('tier:Start')
        _,p=step('period:30')
        assert [x[0] for x in p['options']]==['contract','trial','plans','home']
        assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==0
        c.execute('UPDATE customers SET email="contato@example.com",contact_phone=phone')
        for key,value in [('pix_key','pix-exemplo'),('pix_name','Recebedor exemplo')]:c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(key,value))
        _,p=step('contract');assert p['options'][0][0]=='profile_confirm'
        assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==0
        _,p=step('profile_confirm');assert 'Pagamento via Pix' in p['text']
        assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==0


def test_old_confirm_or_contract_buttons_cannot_skip_the_current_branch():
    with db() as c:
        select_plan(c)
        c.execute('UPDATE customers SET email="contato@example.com",contact_phone=phone')
        call(c,'contract') # Antiga mensagem de confirmação de cadastro.
        call(c,'plans')
        for action in ['profile_confirm','contract','understood']:
            _,p=call(c,action)
            assert 'etapa anterior' in p['text']
            assert p['options'][0][0]=='tier:Start'
            assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==0
        state=json.loads(c.execute('SELECT state FROM conversations').fetchone()[0])
        assert 'profile_next' not in state and 'plan_id' not in state


def test_trial_unavailable_explains_review_or_client_without_resetting_eligibility():
    with db() as c:
        select_plan(c)
        cid=c.execute('SELECT id FROM customers').fetchone()[0]
        c.execute('INSERT INTO trials(customer_id,kind,status,created) VALUES(?,"family","review",?)',(cid,time.time()))
        select_plan(c)
        payload=json.loads(c.execute('SELECT payload FROM outbox ORDER BY id DESC').fetchone()[0])
        assert 'sem confirmação' in payload['text'] and 'trial' not in [x[0] for x in payload['options']]
        c.execute('UPDATE customers SET ever_client=1')
        select_plan(c)
        payload=json.loads(c.execute('SELECT payload FROM outbox ORDER BY id DESC').fetchone()[0])
        assert 'já é ou já foi cliente' in payload['text'] and 'trial' not in [x[0] for x in payload['options']]
        assert c.execute('SELECT count(*) FROM trials').fetchone()[0]==1
        assert c.execute('SELECT count(*) FROM orders').fetchone()[0]==0
