import asyncio
import json
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal
import pyotp
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks, Depends, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from .config import ROOT, DATA, WORKER_TOKEN, COOKIE_SECURE, PRODUCTION, BASE_URL
from .db import db, init_db, setting, audit, queue
from .security import verify_password, token_hash, encrypt, decrypt
from .flow import handle
from .provider import generate, KINDS
from .trial_catalog import TRIAL_CATALOG, LEGACY_TRIAL_CATALOG
from .support_ai import assist
from .notifications import notify

def require_worker(request: Request):
    expected = 'Bearer '+WORKER_TOKEN
    if not secrets.compare_digest(request.headers.get('authorization',''),expected):
        raise HTTPException(401,'Credencial inválida')

def require_admin(request: Request):
    token = request.cookies.get('shelby_session','')
    with db() as c:
        s=c.execute('SELECT * FROM sessions WHERE token=? AND expires>?',(token_hash(token),time.time())).fetchone()
    if not s:
        raise HTTPException(401,'Sessão expirada')
    if request.method not in ['GET','HEAD'] and not secrets.compare_digest(request.headers.get('x-csrf-token',''),s['csrf']):
        raise HTTPException(403,'Token de segurança inválido')
    return dict(s)

async def essentials(cycle):
    from .payments import poll_pending
    from .maintenance import tick
    from .email_smtp import process_outbox
    try:await asyncio.to_thread(process_outbox)
    except Exception:pass
    try:await asyncio.to_thread(poll_pending)
    except Exception:pass
    if cycle%15==0:
        try:await asyncio.to_thread(tick)
        except Exception:pass

async def housekeeping():
    cycle=0
    while True:
        await asyncio.sleep(20)
        cycle+=1
        await essentials(cycle)
        with db() as c:
            # v2.5.4: chamado fora do horário sem recado também chega à equipe depois de 10 minutos.
            from .notifications import flush_pending
            flush_pending(c)
            # Expiração só muda o estado, não dispara mensagem invasiva.
            c.execute('UPDATE conversations SET state="{}" WHERE last_seen<? AND state!="{}"',(time.time()-600,))
            c.execute('DELETE FROM sessions WHERE expires<?',(time.time(),))
            for trial in c.execute('SELECT t.*,i.channel,i.peer FROM trials t JOIN identities i ON i.customer_id=t.customer_id WHERE t.status="generated" AND t.expires!=""').fetchall():
                customer=c.execute('SELECT ever_client FROM customers WHERE id=?',(trial['customer_id'],)).fetchone()
                if customer['ever_client']:
                    continue
                try:
                    delta=datetime.fromisoformat(trial['expires']).timestamp()-time.time()
                except ValueError:
                    continue
                stage='end' if delta<=0 else 'soon' if delta<=900 else 'check' if time.time()-trial['created']>=300 else None
                if not stage:
                    continue
                # Somente no canal que recebeu o acesso; demais não recebem lembretes.
                peer=trial['peer'];connection_id=0
                if peer.startswith('conn:'):
                    _,value,peer=peer.split(':',2);connection_id=int(value)
                origin=c.execute('SELECT channel,peer FROM outbox WHERE payload LIKE ? AND channel=? AND peer=? AND connection_id=? LIMIT 1',('%Seu teste está pronto%',trial['channel'],peer,connection_id)).fetchone()
                if not origin:
                    continue
                conv=c.execute('SELECT paused FROM conversations WHERE channel=? AND peer=?',(trial['channel'],trial['peer'])).fetchone()
                if conv and conv['paused']:
                    continue
                key=f'reminder:{trial["id"]}:{trial["channel"]}:{stage}'
                if c.execute('SELECT 1 FROM settings WHERE key=?',(key,)).fetchone():
                    continue
                text={'check':'Conseguiu acessar e assistir?','soon':'⏰ Seu teste termina em até 15 minutos. Gostou da experiência? Escolha um plano para continuar.','end':'⏰ Seu teste foi encerrado. Conheça os planos para continuar com a Shelby Systems.'}[stage]
                queue(c,trial['channel'],trial['peer'],text,[['access_ok','✅ Estou assistindo'],['support','🛠️ Preciso de ajuda'],['plans','💳 Contratar agora']] if stage=='check' else [['plans','💳 Contratar agora'],['support','🛠️ Tirar uma dúvida']])
                c.execute('INSERT INTO settings VALUES(?,"sent")',(key,))
                if stage=='end':
                    c.execute('UPDATE trials SET status="expired" WHERE id=?',(trial['id'],))

@asynccontextmanager
async def lifespan(app):
    init_db()
    # Requisições interrompidas não são repetidas automaticamente.
    with db() as c:
        c.execute('UPDATE trials SET status="review" WHERE status IN ("reserved","requesting")')
        c.execute('UPDATE master_trials SET status="review",finished=?,detail="restart_no_confirmation" WHERE status IN ("reserved","requesting")',(time.time(),))
    task=asyncio.create_task(housekeeping())
    yield
    task.cancel()

app=FastAPI(title='Shelby Systems',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
app.mount('/static',StaticFiles(directory=ROOT/'app/static'),name='static')
templates=Jinja2Templates(directory=ROOT/'app/templates')

@app.middleware('http')
async def secure_headers(request, call_next):
    # Origin obrigatório nos formulários do navegador; API dos workers usa Bearer.
    if request.method not in ['GET','HEAD','OPTIONS'] and not request.url.path.startswith(('/internal/','/api/payments/webhook/')):
        origin=request.headers.get('origin','')
        if origin != BASE_URL:
            return JSONResponse({'detail':'Origem não autorizada'},status_code=403)
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['Content-Security-Policy']="default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
    if request.url.path not in ['/health'] and not request.url.path.startswith('/static/'):
        response.headers['Cache-Control']='no-store'
    elif request.url.path.startswith('/static/'):
        response.headers['Cache-Control']='no-cache, must-revalidate'
    if PRODUCTION:
        response.headers['Strict-Transport-Security']='max-age=31536000'
    return response

APP_VERSION='2.5.6'

@app.get('/health')
def health():
    return {'status':'ok','version':APP_VERSION}

@app.get('/',response_class=HTMLResponse)
def root(request: Request):
    try:
        require_admin(request)
    except HTTPException:
        return RedirectResponse('/login',303)
    return templates.TemplateResponse(request=request,name='panel.html',context={})

@app.get('/login',response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request=request,name='login.html',context={})

class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)
    otp: str = Field(default='',max_length=6)

@app.post('/auth/login')
def login(body: Login, request: Request):
    # Usa endereço direto, não confia em X-Forwarded-For fornecido pelo cliente.
    key=(request.client.host if request.client else 'unknown')+':'+body.email.lower()
    with db() as c:
        a=c.execute('SELECT * FROM attempts WHERE key=?',(key,)).fetchone()
        if a and a['until']>time.time():
            raise HTTPException(429,'Muitas tentativas. Aguarde 15 minutos.')
        admin=c.execute('SELECT * FROM admins WHERE email=?',(body.email.lower(),)).fetchone()
        valid=bool(admin and verify_password(body.password,admin['password']))
        step=int(time.time())//30
        if valid and admin['totp']:
            valid=pyotp.TOTP(decrypt(admin['totp'])).verify(body.otp,valid_window=0) and step>admin['last_totp']
        if not valid:
            count=(a['failures'] if a and a['until']>time.time()-900 else 0)+1
            c.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?)',(key,count,time.time()+900 if count>=5 else time.time()))
            # Commit antes de levantar exceção.
            c.commit()
            raise HTTPException(401,'Dados de acesso inválidos')
        c.execute('DELETE FROM attempts WHERE key=?',(key,))
        if admin['totp']:
            c.execute('UPDATE admins SET last_totp=? WHERE id=?',(step,admin['id']))
        token,csrf=secrets.token_urlsafe(48),secrets.token_urlsafe(32)
        c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(token_hash(token),csrf,admin['id'],time.time()+3600))
        audit(c,admin['email'],'login')
    response=JSONResponse({'ok':True})
    response.set_cookie('shelby_session',token,max_age=3600,httponly=True,secure=COOKIE_SECURE,samesite='strict',path='/')
    return response

@app.get('/api/session')
def session(s=Depends(require_admin)):
    return {'csrf':s['csrf']}

@app.post('/auth/logout')
def logout(s=Depends(require_admin)):
    with db() as c:
        c.execute('DELETE FROM sessions WHERE token=?',(s['token'],))
    r=JSONResponse({'ok':True})
    r.delete_cookie('shelby_session')
    return r

@app.get('/api/dashboard')
def dashboard(s=Depends(require_admin)):
    with db() as c:
        from .master import master_customer_ids
        masters=master_customer_ids(c)
        rows=c.execute('SELECT id,ever_client FROM customers').fetchall()
        return {'customers':sum(r['id'] not in masters for r in rows), 'clients':sum(r['id'] not in masters and r['ever_client'] for r in rows), 'review':c.execute('SELECT count(*) FROM orders WHERE status="review"').fetchone()[0], 'tickets':c.execute('SELECT count(*) FROM tickets WHERE status="open"').fetchone()[0], 'trials':c.execute('SELECT count(*) FROM trials').fetchone()[0], 'revenue':c.execute('SELECT coalesce(sum(amount),0) FROM orders WHERE status IN ("paid","fulfilled")').fetchone()[0], 'connections':[dict(r) for r in c.execute('SELECT channel,status,updated FROM connections')], 'delivery_errors':c.execute('SELECT count(*) FROM outbox WHERE status="failed"').fetchone()[0]}

from .marketing import register as register_marketing, handle_optout
from .panel_api import register
register(app, require_admin)
from .payments import register as register_payments
register_payments(app, require_admin)
from .maintenance import register as register_maintenance
register_maintenance(app, require_admin)
register_marketing(app, require_admin)
from .instances import register as register_instances
register_instances(app,require_admin,require_worker)
from .robots import register as register_robots
register_robots(app,require_admin,require_worker)
from .campaign_delivery import register as register_delivery
register_delivery(app,require_admin,require_worker)

from .account_profile import register as register_account_profile
register_account_profile(app,require_admin)
from .studio import register as register_studio
register_studio(app,require_admin)
from .client_area import register as register_client_area
register_client_area(app,require_admin,templates)
from .robot_client import register as register_robot_client
register_robot_client(app,require_admin)
from .email_smtp import register as register_email
register_email(app,require_admin)
from .sheets_sync import register as register_sheets_sync
register_sheets_sync(app,require_admin)
from .product_catalog import register as register_products
register_products(app,require_admin)

TABLES={'customers','orders','plans','tickets','apps','audit','trials','conversations'}
@app.get('/api/{table}')
def listing(table: str,s=Depends(require_admin)):
    if table not in TABLES:
        raise HTTPException(404)
    with db() as c:
        if table=='orders':
            rows=c.execute('SELECT o.*,c.name,c.phone,coalesce(p.tier,a.name,pr.name,p.service) AS service,p.days,p.devices,d.status AS delivery_status,d.detail AS delivery_detail FROM orders o JOIN customers c ON c.id=o.customer_id LEFT JOIN plans p ON p.id=o.plan_id LEFT JOIN apps a ON a.id=o.app_id LEFT JOIN products pr ON pr.id=o.product_id LEFT JOIN deliveries d ON d.order_id=o.id ORDER BY o.id DESC LIMIT 500').fetchall()
        elif table=='trials':
            rows=c.execute('SELECT t.id,t.customer_id,t.kind,t.status,t.expires,t.created,c.name,c.phone FROM trials t JOIN customers c ON c.id=t.customer_id ORDER BY t.id DESC LIMIT 500').fetchall()
        else:
            rows=c.execute(f'SELECT * FROM {table} ORDER BY rowid DESC LIMIT 500').fetchall()
        result=[dict(r) for r in rows]
        for row in result:
            row.pop('access',None)
            if 'delivery_content' in row:
                row['has_delivery_content']=bool(row.pop('delivery_content'))
        return result

class PlanEdit(BaseModel):
    price: int = Field(ge=0,le=10000000)
    active: bool

@app.put('/api/plans/{plan_id}')
def edit_plan(plan_id: int, body: PlanEdit,s=Depends(require_admin)):
    if body.active and body.price<100:
        raise HTTPException(400,'Defina um preço antes de disponibilizar o plano')
    with db() as c:
        c.execute('UPDATE plans SET price=?,active=? WHERE id=?',(body.price,int(body.active),plan_id))
        audit(c,str(s['admin_id']),'plan_updated',plan_id)
    return {'ok':True}

class AppEdit(BaseModel):
    name: str = Field(min_length=2,max_length=100)
    price: int = Field(ge=0,le=10000000)
    validity: str = Field(min_length=2,max_length=100)
    brands: str = Field(default='',max_length=300)
    instructions: str = Field(default='',max_length=2000)
    active: bool = True
    store_url: str = Field(default='',max_length=500)
    license_type: Literal['free','paid'] = 'paid'
    trial_days: int = Field(default=0,ge=0,le=365)
    trial_kinds: str | None = Field(default=None,max_length=300)
    delivery_mode: Literal['manual','automatic'] = 'manual'
    delivery_content: str = Field(default='',max_length=15000)

    def checked_kinds(self):
        if self.trial_kinds is None:return None
        kinds=list(dict.fromkeys(v.strip() for v in self.trial_kinds.split(',') if v.strip()))
        if any(k not in KINDS for k in kinds):raise HTTPException(422,'Modalidade de teste desconhecida')
        return ','.join(kinds)

    @classmethod
    def checked_url(cls,value):
        from urllib.parse import urlparse
        p=urlparse(value)
        if value and (p.scheme!='https' or p.hostname not in ['play.google.com','apps.apple.com','www.amazon.com','amazon.com','www.amazon.com.br','amazon.com.br']):
            raise HTTPException(400,'Use um link HTTPS da Google Play, App Store ou Amazon')
        return value

@app.post('/api/apps')
def add_app(body: AppEdit,s=Depends(require_admin)):
    AppEdit.checked_url(body.store_url)
    with db() as c:
        from .security import encrypt as _enc
        c.execute('INSERT INTO apps(name,price,validity,brands,instructions,active,store_url,license_type,trial_days,trial_kinds,delivery_mode,delivery_content) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(body.name,body.price,body.validity,body.brands,body.instructions,int(body.active),body.store_url,body.license_type,body.trial_days,body.checked_kinds() or '',body.delivery_mode,_enc(body.delivery_content) if body.delivery_content.strip() else ''))
        audit(c,str(s['admin_id']),'app_created',body.name)
    return {'ok':True}

@app.put('/api/apps/{app_id}')
def update_app(app_id:int,body:AppEdit,s=Depends(require_admin)):
    AppEdit.checked_url(body.store_url)
    with db() as c:
        from .security import encrypt as _enc
        # Conteúdo de entrega vazio no formulário mantém o já cadastrado.
        c.execute('UPDATE apps SET name=?,price=?,validity=?,brands=?,instructions=?,active=?,store_url=?,license_type=?,trial_days=?,trial_kinds=coalesce(?,trial_kinds),delivery_mode=?,delivery_content=CASE WHEN ?<>"" THEN ? ELSE delivery_content END WHERE id=?',(body.name,body.price,body.validity,body.brands,body.instructions,int(body.active),body.store_url,body.license_type,body.trial_days,body.checked_kinds(),body.delivery_mode,body.delivery_content.strip(),_enc(body.delivery_content) if body.delivery_content.strip() else '',app_id))
        audit(c,str(s['admin_id']),'app_updated',app_id)
    return {'ok':True}

class CustomerEdit(BaseModel):
    name: str = Field(min_length=1,max_length=100)
    phone: str = Field(pattern=r'^\d{10,15}$')
    # Sem marcar que já comprou, cadastro manual nasce Interessado, não Cliente.
    ever_client: bool = False
    plan: str = Field(default='',max_length=100)
    expires: str = Field(default='',max_length=100)
    devices: int = Field(default=1,ge=1,le=4)
    email: str = Field(default='',max_length=254)

@app.post('/api/customers')
def customer_add(body:CustomerEdit,s=Depends(require_admin)):
    with db() as c:
        if c.execute('SELECT 1 FROM customers WHERE phone=?',(body.phone,)).fetchone():
            raise HTTPException(409,'Número já cadastrado. Edite o cadastro existente.')
        c.execute('INSERT INTO customers(phone,name,ever_client,plan,expires,devices,email) VALUES(?,?,?,?,?,?,?)',(body.phone,body.name,int(body.ever_client),body.plan,body.expires,body.devices,body.email))
        audit(c,str(s['admin_id']),'customer_created',body.phone[-4:])
    return {'ok':True}

@app.put('/api/customers/{customer_id}')
def customer_update(customer_id:int,body:CustomerEdit,s=Depends(require_admin)):
    with db() as c:
        # Nunca apaga a condição de ex-cliente para liberar testes.
        c.execute('UPDATE customers SET name=?,ever_client=max(ever_client,?),plan=?,expires=?,devices=?,email=? WHERE id=? AND phone=?',(body.name,int(body.ever_client),body.plan,body.expires,body.devices,body.email,customer_id,body.phone))
        audit(c,str(s['admin_id']),'customer_updated',customer_id)
    return {'ok':True}

class OrderAction(BaseModel):
    action: Literal['paid','fulfilled','cancelled']
    access: str = Field(default='',max_length=15000)
    expires: str = Field(default='',max_length=100)

@app.post('/api/orders/{order_id}/action')
def order_action(order_id:int,body:OrderAction,s=Depends(require_admin)):
    from .orders import apply_action, OrderError
    with db() as c:
        try:
            apply_action(c,order_id,body.action,str(s['admin_id']),body.access,body.expires)
        except OrderError as exc:
            raise HTTPException(exc.status,exc.detail if exc.status!=404 else None)
    return {'ok':True}

class TicketAction(BaseModel):
    action: Literal['take','reply','close','resume','assume']
    text: str = Field(default='',max_length=4000)
    notify: bool = True

@app.post('/api/tickets/{ticket_id}/action')
def ticket_action(ticket_id:int,body:TicketAction,s=Depends(require_admin)):
    with db() as c:
        ticket=c.execute('SELECT * FROM tickets WHERE id=?',(ticket_id,)).fetchone()
        if not ticket:
            raise HTTPException(404)
        if body.action in ['take','assume']:
            # Assumir no painel também silencia o Assistente IA neste chamado (v2.5.3).
            from .resolve import assume_ticket
            assume_ticket(c,ticket,str(s['admin_id']))
        if body.action=='resume':
            c.execute('UPDATE conversations SET paused=0 WHERE channel=? AND peer=?',(ticket['channel'],ticket['peer']))
        if body.action=='close':
            from .resolve import close_ticket
            close_ticket(c,ticket,str(s['admin_id']),notify_client=body.notify)
            return {'ok':True}
        if body.action=='reply' and body.text.strip():
            c.execute('INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,"outgoing",?,?)',(ticket_id,body.text,time.time()))
            if ticket['channel']!='cliente':queue(c,ticket['channel'],ticket['peer'],body.text,kind='support')
        audit(c,str(s['admin_id']),'ticket_'+body.action,ticket_id)
    return {'ok':True}

PUBLIC_SETTINGS=['client_area_enabled','master_enabled','master_whatsapp_phones','master_telegram_ids','external_bridge_enabled','pix_key','pix_name','support_phone','trials_enabled','provider_response','provider_success_regex','provider_user_field','provider_password_field','provider_message_field','provider_expiry_field','provider_expiry_format','provider_expiry_regex','provider_method','pix_bank','support_group_url','admin_telegram_peer','support_ai_enabled','support_ai_model','support_ai_daily_limit','support_ai_instructions','ticket_resolved_message','support_ai_provider','support_ai_knowledge','support_ai_max_rounds','support_ai_while_waiting','notify_connected_number','support_hours_json','support_ai_min_attempts']
# Textos longos permitidos (demais configurações: até 1.000 caracteres).
LONG_SETTINGS={'support_ai_knowledge':8000,'support_ai_instructions':4000}
@app.get('/api/config/settings')
def config_get(s=Depends(require_admin)):
    with db() as c:
        result={key:setting(c,key) for key in PUBLIC_SETTINGS}
        result['support_ai_key_configured']=bool(setting(c,'support_ai_key'))
        from .support_ai import status as ai_status
        result['support_ai_status']=ai_status(c)
        from .support_ai import PROVIDERS, provider as ai_provider
        result['support_ai_provider']=ai_provider(c)
        result['support_ai_providers']=[{'id':k,'label':v['label'],'model':v['model']} for k,v in PROVIDERS.items()]
        result['urls_configured']={k:bool(setting(c,'trial_url_'+k)) for k in KINDS}
        result['trial_catalog']=TRIAL_CATALOG
        result['legacy_trial_catalog']=LEGACY_TRIAL_CATALOG
        return result

@app.post('/api/config/support-ai/test')
def support_ai_test(s=Depends(require_admin)):
    from .support_ai import test_connection
    with db() as c:
        result=test_connection(c)
        audit(c,str(s['admin_id']),'support_ai_test','ok' if result['ok'] else 'falhou')
    return JSONResponse(result,headers={'Cache-Control':'no-store'})

from .provider_returns import register as register_provider_returns
register_provider_returns(app,require_admin)

@app.get('/api/config/provider-diagnostics')
def provider_diagnostics(s=Depends(require_admin)):
    from .provider_checks import local_diagnostics,explanation,ERRORS
    with db() as c:
        from .provider_returns import purge
        purge(c)
        report=local_diagnostics(c,TRIAL_CATALOG+LEGACY_TRIAL_CATALOG)
        recent=[]
        for source,query in [('master','SELECT id,kind,status,created,detail FROM master_trials ORDER BY id DESC LIMIT 10'),('client','SELECT id AS attempt_id,trial_id AS id,kind,status,created,detail FROM trial_attempts ORDER BY id DESC LIMIT 10')]:
            for r in c.execute(query):
                code=r['detail']
                safe_code=code if code in ERRORS or code in ['credentials_received','connection_or_timeout','response_not_recognized','response_too_large','restart_no_confirmation','master_revoked','admin_recorded_credentials'] or re.fullmatch(r'http_[1-5][0-9]{2}',code) else 'status_recorded'
                snapshot=c.execute('SELECT id,http_status,media_type,byte_count FROM provider_returns WHERE source=? AND trial_id=? AND (? IS NULL OR attempt_id=?) AND created>=? ORDER BY id DESC LIMIT 1',(source,r['id'],r['attempt_id'] if source=='client' else None,r['attempt_id'] if source=='client' else None,time.time()-7*86400)).fetchone()
                recent.append({'return':dict(snapshot) if snapshot else None,'source':source,'id':r['id'],'kind':r['kind'],'status':r['status'],'created':r['created'],'code':safe_code,'problem':explanation(safe_code) if safe_code in ERRORS else None})
        report['recent']=sorted(recent,key=lambda r:r['created'],reverse=True)[:10]
    return JSONResponse(report,headers={'Cache-Control':'no-store'})

@app.post('/api/config/trial-links/{kind}/reveal')
def trial_link_reveal(kind:str,s=Depends(require_admin)):
    if kind not in KINDS:raise HTTPException(404,'Modalidade inválida')
    with db() as c:
        value=setting(c,'trial_url_'+kind)
        if not value:raise HTTPException(404,'Link ainda não configurado')
        audit(c,str(s['admin_id']),'trial_link_viewed',kind)
    from .provider_checks import read_link,PreflightError,explanation
    try:url=read_link(value)
    except PreflightError as exc:raise HTTPException(409,explanation(exc.code)['title']+'. '+explanation(exc.code)['hint'])
    return JSONResponse({'url':url},headers={'Cache-Control':'no-store'})

@app.post('/api/config/trial-links/{kind}/remove')
def trial_link_remove(kind:str,body:dict,s=Depends(require_admin)):
    if kind not in KINDS:raise HTTPException(404,'Modalidade inválida')
    if body.get('confirmed') is not True:raise HTTPException(400,'Confirme a remoção do link')
    with db() as c:
        c.execute('DELETE FROM settings WHERE key=?',('trial_url_'+kind,))
        audit(c,str(s['admin_id']),'trial_link_removed',kind)
    return {'ok':True}

# Chaves próprias do Shelby Systems: não são credenciais de terceiros.
@app.get('/api/integrations/own-keys')
def own_keys_status(s=Depends(require_admin)):
    with db() as c:
        configured=all(setting(c,k) for k in ('own_bridge_app_key','own_bridge_auth_key'))
        return {'configured':configured,'enabled':setting(c,'external_bridge_enabled')=='true',
                'compatible_with_provider':False,'inbound_api_enabled':False}

@app.post('/api/integrations/own-keys/generate')
def own_keys_generate(body:dict,s=Depends(require_admin)):
    if body.get('confirm_rotate') is not True:
        raise HTTPException(400,'Confirme a criação ou substituição das duas chaves')
    with db() as c:
        exists=any(setting(c,k) for k in ('own_bridge_app_key','own_bridge_auth_key'))
        if exists and body.get('rotate') is not True:
            raise HTTPException(409,'Chaves existentes: use a ação explícita de substituir')
        app_key=str(100000000000+secrets.randbelow(900000000000))
        auth_key=secrets.token_urlsafe(24)
        for key,val in (('own_bridge_app_key',app_key),('own_bridge_auth_key',auth_key)):
            c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)',(key,encrypt(val)))
        audit(c,str(s['admin_id']),'own_bridge_keys_rotated' if exists else 'own_bridge_keys_created')
    return JSONResponse({'app_key':app_key,'auth_key':auth_key,'provider_compatibility':'unverified'},headers={'Cache-Control':'no-store'})

@app.post('/api/integrations/own-keys/reveal')
def own_keys_reveal(s=Depends(require_admin)):
    with db() as c:
        app=setting(c,'own_bridge_app_key')
        auth=setting(c,'own_bridge_auth_key')
        if not app or not auth: raise HTTPException(404,'Gere as chaves primeiro')
        audit(c,str(s['admin_id']),'own_bridge_keys_revealed')
    return JSONResponse({'app_key':decrypt(app),'auth_key':decrypt(auth)},headers={'Cache-Control':'no-store'})

@app.post('/api/integrations/own-keys/revoke')
def own_keys_revoke(body:dict,s=Depends(require_admin)):
    if body.get('confirmed') is not True:
        raise HTTPException(400,'Confirme a revogação das chaves')
    with db() as c:
        c.execute("DELETE FROM settings WHERE key IN ('own_bridge_app_key','own_bridge_auth_key')")
        audit(c,str(s['admin_id']),'own_bridge_keys_revoked')
    return {'ok':True}

@app.put('/api/config/settings')
def config_put(body:dict,s=Depends(require_admin)):
    from urllib.parse import urlparse
    with db() as c:
        for key,value in body.items():
            if key in PUBLIC_SETTINGS:
                if len(str(value))>LONG_SETTINGS.get(key,1000):
                    raise HTTPException(400,'Valor excessivo' if key not in LONG_SETTINGS else f'Texto muito longo: máximo de {LONG_SETTINGS[key]} caracteres')
                if key in ['trials_enabled','support_ai_enabled','external_bridge_enabled','master_enabled','client_area_enabled','support_ai_while_waiting','notify_connected_number'] and value not in ['true','false']:
                    raise HTTPException(400,'Use true ou false')
                if key in ['master_whatsapp_phones','master_telegram_ids']:
                    from .master import canonical_contacts
                    try:value=canonical_contacts(value,'whatsapp' if key=='master_whatsapp_phones' else 'telegram')
                    except ValueError as exc:raise HTTPException(400,str(exc))
                if key=='admin_telegram_peer' and value and not str(value).lstrip('-').isdigit():
                    raise HTTPException(400,'ID Telegram inválido')
                if key=='support_ai_daily_limit' and (not str(value).isdigit() or not 1<=int(value)<=100):
                    raise HTTPException(400,'Limite diário: 1 a 100')
                if key=='support_ai_max_rounds' and (not str(value).isdigit() or not 1<=int(value)<=20):
                    raise HTTPException(400,'Rodadas da IA: 1 a 20')
                if key=='support_ai_min_attempts' and (not str(value).isdigit() or not 1<=int(value)<=10):
                    raise HTTPException(400,'Tentativas mínimas da IA: 1 a 10')
                if key=='support_hours_json':
                    from .hours import validate as validate_hours
                    try:value=validate_hours(value)
                    except ValueError as exc:raise HTTPException(400,str(exc))
                if key=='support_ai_provider' and value not in ['gemini','openai','groq']:
                    raise HTTPException(400,'Provedor de IA inválido: use gemini, openai ou groq')
                if key=='support_ai_model' and value and not re.fullmatch(r'[A-Za-z0-9._:/-]{2,80}',str(value)):
                    raise HTTPException(400,'Nome de modelo inválido')
                if key in ['support_group_url'] and value:
                    u=urlparse(str(value))
                    allowed=['t.me','chat.whatsapp.com']
                    if u.scheme!='https' or u.hostname not in allowed:
                        raise HTTPException(400,'Link de loja ou grupo inválido')
                if key=='provider_method' and value not in ['GET','POST']:
                    raise HTTPException(400,'Método inválido')
                if key=='provider_response' and value not in ['text','json']:
                    raise HTTPException(400,'Formato inválido')
                if key.endswith('_regex') and value:
                    try:
                        re.compile(str(value))
                    except re.error:
                        raise HTTPException(400,'Expressão inválida')
                c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(key,str(value)))
            elif key=='support_ai_key' and value:
                if len(str(value))>300 or not re.fullmatch(r'\S{10,300}',str(value).strip()):
                    raise HTTPException(400,'Chave de IA inválida')
                c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(key,encrypt(str(value).strip())))
            elif key.startswith('trial_url_') and key[10:] in KINDS and value:
                p=urlparse(str(value))
                if p.scheme!='https' or p.hostname!='prpainel.online' or not p.path.startswith('/api/chatbot/'):
                    raise HTTPException(400,'Use um endpoint HTTPS do seu painel fornecedor')
                c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(key,encrypt(str(value))))
        audit(c,str(s['admin_id']),'settings_updated')
    return {'ok':True}

def channel_check(channel):
    if channel not in ('whatsapp','telegram'):
        raise HTTPException(404,'Canal não encontrado')

@app.get('/api/connections/{channel}/qr')
def connection_qr(channel:str,s=Depends(require_admin)):
    channel_check(channel)
    with db() as c:
        row=c.execute('SELECT * FROM connections WHERE channel=?',(channel,)).fetchone()
        result=dict(row) if row else {'status':'offline','qr':'','updated':0,'qr_created':0,'identity':'','detail':''}
        result['worker_online']=time.time()-result['updated']<90
        if not result['worker_online']:
            result.update(status='offline',qr='')
        if time.time()-result['qr_created']>45 or result['status']!='qr_required':
            result['qr']=''
        result['qr_expires']=result['qr_created']+45 if result['qr'] else 0
        # v2.5.6: código de pareamento (conectar pelo número, sem ler QR).
        pair_created=float(result.get('pair_created') or 0)
        if not result.get('pair_code') or result['status']!='code_required' or time.time()-pair_created>PAIR_CODE_TTL:
            result['pair_code']=''
        result['pair_expires']=pair_created+PAIR_CODE_TTL if result.get('pair_code') else 0
        result['enabled']=bool(c.execute('SELECT enabled FROM channel_controls WHERE channel=?',(channel,)).fetchone()['enabled'])
        result['attendance']=bool(c.execute('SELECT attendance FROM channel_controls WHERE channel=?',(channel,)).fetchone()['attendance'])
        result['configured']=bool(setting(c,'telegram_token') or __import__('os').getenv('TELEGRAM_BOT_TOKEN')) if channel=='telegram' else True
        cmd=c.execute('SELECT id,action,status,message,created FROM connection_commands WHERE channel=? ORDER BY id DESC LIMIT 1',(channel,)).fetchone()
        result['command']=dict(cmd) if cmd else None
        return result

PAIR_CODE_TTL=160

class ChannelAction(BaseModel):
    action: Literal['connect','refresh','disconnect','pause','resume','reset','pair']
    phone: str = Field(default='',max_length=30)

@app.post('/api/connections/{channel}/action')
def channel_action(channel:str,body:ChannelAction,s=Depends(require_admin)):
    channel_check(channel)
    phone=''
    if body.action=='pair':
        if channel!='whatsapp':
            raise HTTPException(400,'Código de pareamento disponível apenas para WhatsApp.')
        phone=re.sub(r'\D','',body.phone)
        if not re.fullmatch(r'[1-9]\d{9,14}',phone):
            raise HTTPException(422,'Informe o número com DDI e DDD, só números. Ex.: 5562999998888')
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT updated,status FROM connections WHERE channel=?',(channel,)).fetchone()
        if not row or time.time()-row['updated']>90:
            raise HTTPException(409,'O serviço deste canal está parado. Inicie os serviços pelo Docker e tente novamente.')
        pending=c.execute("SELECT id FROM connection_commands WHERE channel=? AND status IN ('pending','processing') AND created>?",(channel,time.time()-120)).fetchone()
        if pending:
            raise HTTPException(409,'Uma ação já está em andamento. Aguarde a atualização do status.')
        if channel=='whatsapp' and body.action in ('connect','pair') and row['status']=='connected':
            raise HTTPException(409,'WhatsApp já conectado. Para trocar a conta, desconecte primeiro.')
        if body.action in ('pause','resume'):
            c.execute('UPDATE channel_controls SET attendance=? WHERE channel=?',(body.action=='resume',channel))
        else:
            c.execute('UPDATE channel_controls SET enabled=? WHERE channel=?',(body.action not in ('disconnect','reset'),channel))
        c.execute("UPDATE connection_commands SET status='failed',message='A ação expirou. Tente novamente.' WHERE channel=? AND status IN ('pending','processing')",(channel,))
        cur=c.execute('INSERT INTO connection_commands(channel,action,created,phone) VALUES(?,?,?,?)',(channel,body.action,time.time(),phone))
        if body.action in ('disconnect','connect','pair'):
            c.execute("UPDATE connections SET qr='',qr_created=0,pair_code='',pair_created=0 WHERE channel=?",(channel,))
        audit(c,str(s['admin_id']),'channel_'+body.action,channel+(' ****'+phone[-4:] if phone else ''))
        return {'ok':True,'id':cur.lastrowid}

class TelegramConfig(BaseModel):
    token: str = Field(min_length=20,max_length=200)

@app.put('/api/connections/telegram/config')
def telegram_config(body:TelegramConfig,s=Depends(require_admin)):
    token=body.token.strip()
    if not re.fullmatch(r'[0-9]{5,20}:[A-Za-z0-9_-]{20,150}',token):
        raise HTTPException(422,'Confira o token fornecido pelo BotFather.')
    with db() as c:
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('telegram_token',encrypt(token)))
        audit(c,str(s['admin_id']),'telegram_token_updated')
    return {'ok':True}

@app.get('/internal/channels/{channel}',dependencies=[Depends(require_worker)])
def worker_channel(channel:str):
    channel_check(channel)
    with db() as c:
        enabled=bool(c.execute('SELECT enabled FROM channel_controls WHERE channel=?',(channel,)).fetchone()['enabled'])
        result={'enabled':enabled,'attendance':bool(c.execute('SELECT attendance FROM channel_controls WHERE channel=?',(channel,)).fetchone()['attendance'])}
        if channel=='telegram':
            stored=setting(c,'telegram_token')
            result['token']=decrypt(stored) if stored else __import__('os').getenv('TELEGRAM_BOT_TOKEN','')
        return result

@app.get('/internal/commands/{channel}',dependencies=[Depends(require_worker)])
def worker_commands(channel:str):
    channel_check(channel)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute("UPDATE connection_commands SET status='failed',message='A ação expirou. Tente novamente.' WHERE channel=? AND status IN ('pending','processing') AND created<?",(channel,time.time()-120))
        row=c.execute("SELECT * FROM connection_commands WHERE channel=? AND status='pending' ORDER BY id LIMIT 1",(channel,)).fetchone()
        if not row:
            return []
        c.execute("UPDATE connection_commands SET status='processing',claimed=? WHERE id=?",(time.time(),row['id']))
        item={'id':row['id'],'action':row['action']}
        if 'phone' in row.keys() and row['phone']:
            item['phone']=row['phone']
        return [item]

class CommandResult(BaseModel):
    success: bool
    message: str = Field(default='',max_length=300)

@app.post('/internal/commands/{channel}/{command_id}/ack',dependencies=[Depends(require_worker)])
def command_ack(channel:str,command_id:int,body:CommandResult):
    channel_check(channel)
    with db() as c:
        c.execute("UPDATE connection_commands SET status=?,message=? WHERE id=? AND channel=? AND status='processing'",('done' if body.success else 'failed',body.message,command_id,channel))
    return {'ok':True}

@app.get('/api/proofs/{filename}')
def proof(filename:str,s=Depends(require_admin)):
    if not re.fullmatch(r'[a-f0-9]{32}\.(jpg|png|pdf|webp)',filename):
        raise HTTPException(404)
    path=DATA/'proofs'/filename
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path,filename=filename,content_disposition_type='attachment')

class BotEvent(BaseModel):
    channel: Literal['whatsapp','telegram']
    connection_id: int = Field(default=0,ge=0)
    peer: str = Field(min_length=1,max_length=150)
    event_id: str = Field(min_length=1,max_length=150)
    name: str = Field(default='Cliente',max_length=100)
    text: str = Field(default='',max_length=4000)
    action: str = Field(default='',max_length=100)
    username: str = Field(default='',max_length=100)
    verified_phone: str|None = Field(default=None,pattern=r'^\d{10,15}$')
    attachment: str = Field(default='',max_length=100)
    media: str = Field(default='',max_length=20)

@app.post('/internal/events',dependencies=[Depends(require_worker)])
def bot_event(body:BotEvent, background:BackgroundTasks):
    from .textsafe import ignored_peer, clean, looks_like_media, MARKERS
    if ignored_peer(body.peer):
        # v2.5.4: canais (newsletter), transmissões, status e grupos nunca abrem atendimento.
        return {'ok':True,'ignored':True}
    # Nunca tratar corpo de mídia (base64) como texto do cliente.
    if body.text and (looks_like_media(body.text) or body.media):
        cleaned=clean(body.text).strip()
        if cleaned in MARKERS:
            body.media=body.media or {'[imagem]':'image','[áudio]':'audio','[vídeo]':'video','[figurinha]':'sticker'}.get(cleaned,'document')
            body.text=''
        else:
            body.text=cleaned
    elif body.text:
        body.text=clean(body.text)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if handle_optout(c,body.model_dump()):
            return {'ok':True,'marketing_opted_out':True}
        if body.connection_id:
            control=c.execute('SELECT enabled,attendance FROM service_accounts WHERE id=? AND channel=?',(body.connection_id,body.channel)).fetchone()
        else:control=c.execute('SELECT enabled,attendance FROM channel_controls WHERE channel=?',(body.channel,)).fetchone()
        if not control or not control['enabled'] or not control['attendance']:
            return {'ok':True,'paused':True}
        result=handle(c,body.model_dump())
        if body.text:
            ticket=c.execute('SELECT id FROM tickets WHERE channel=? AND peer=? AND status="open" ORDER BY id DESC LIMIT 1',(body.channel,body.peer)).fetchone()
            if ticket:
                marker='support_msg:'+body.channel+':'+body.event_id
                if not c.execute('SELECT 1 FROM settings WHERE key=?',(marker,)).fetchone():
                    c.execute('INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,"incoming",?,?)',(ticket['id'],body.text,time.time()))
                    c.execute('INSERT INTO settings VALUES(?,"received")',(marker,))
    if result:
        if isinstance(result,dict) and result.get('master_trial'):
            background.add_task(generate,result['trial_id'],result['channel'],result['peer'],master=True)
        elif isinstance(result,dict):
            background.add_task(assist, **{k:v for k,v in result.items() if k!='support_ai'})
        else:
            background.add_task(generate,*result)
    return {'ok':True}

@app.get('/internal/outbox/{channel}',dependencies=[Depends(require_worker)])
def outbox(channel:Literal['whatsapp','telegram']):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        control=c.execute('SELECT enabled,attendance FROM channel_controls WHERE channel=?',(channel,)).fetchone()
        if not control or not control['enabled'] or not control['attendance']:
            return []
        rows=c.execute('SELECT * FROM outbox WHERE channel=? AND connection_id=0 AND status IN ("pending","leased") AND available<=? ORDER BY id LIMIT 10',(channel,time.time())).fetchall()
        for row in rows:
            c.execute('UPDATE outbox SET status="leased",available=? WHERE id=?',(time.time()+60,row['id']))
        return [{'id':r['id'],'peer':r['peer'],'payload':json.loads(r['payload'])} for r in rows]

class Ack(BaseModel):
    success: bool
    skipped: bool = False

@app.post('/internal/outbox/{message_id}/ack',dependencies=[Depends(require_worker)])
def ack(message_id:int,body:Ack):
    with db() as c:
        row=c.execute('SELECT payload FROM outbox WHERE id=?',(message_id,)).fetchone()
        if not row:raise HTTPException(404)
        optional=json.loads(row['payload']).get('media')=='welcome'
        if body.skipped and not optional:raise HTTPException(400,'Somente a saudação opcional pode ser ignorada')
        status='skipped' if body.skipped else 'sent' if body.success else 'pending'
        c.execute('UPDATE outbox SET status=?,attempts=attempts+1,available=? WHERE id=?',(status,time.time()+30,message_id))
        c.execute("UPDATE outbox SET status='failed' WHERE attempts>=5 AND status IN ('pending','leased')")
    return {'ok':True}

class Connection(BaseModel):
    channel: Literal['whatsapp','telegram']
    status: str = Field(max_length=100)
    qr: str = Field(default='',max_length=300000)
    qr_created: float = 0
    identity: str = Field(default='',max_length=200)
    detail: str = Field(default='',max_length=300)
    pair_code: str = Field(default='',max_length=12,pattern=r'^[A-Z0-9-]*$')
    pair_created: float = 0

@app.post('/internal/connection',dependencies=[Depends(require_worker)])
def connection(body:Connection):
    with db() as c:
        c.execute('INSERT OR REPLACE INTO connections(channel,status,qr,updated,qr_created,identity,detail,pair_code,pair_created) VALUES(?,?,?,?,?,?,?,?,?)',(body.channel,body.status,body.qr,time.time(),body.qr_created,body.identity,body.detail,body.pair_code,body.pair_created))
    return {'ok':True}

@app.get('/internal/media-allowed/{channel}',dependencies=[Depends(require_worker)])
def media_allowed(channel:Literal['whatsapp','telegram'],peer:str):
    with db() as c:
        r=c.execute('SELECT state,paused FROM conversations WHERE channel=? AND peer=?',(channel,peer)).fetchone()
        return {'allowed':bool(r and not r['paused'] and json.loads(r['state']).get('await')=='proof')}

@app.post('/internal/proof',dependencies=[Depends(require_worker)])
async def upload_proof(file:UploadFile):
    raw=await file.read(5*1024*1024+1)
    if len(raw)>5*1024*1024:
        raise HTTPException(413,'Máximo de 5 MB')
    ext='pdf' if raw.startswith(b'%PDF-') else 'png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'jpg' if raw.startswith(b'\xff\xd8\xff') else 'webp' if raw.startswith(b'RIFF') and raw[8:12]==b'WEBP' else None
    if not ext:
        raise HTTPException(400,'Envie imagem ou PDF')
    path=DATA/'proofs'
    path.mkdir(exist_ok=True)
    filename=secrets.token_hex(16)+'.'+ext
    (path/filename).write_bytes(raw)
    return {'filename':filename}

