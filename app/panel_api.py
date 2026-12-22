"""Consultas do painel; acesso administrativo, sem alterar o fluxo comercial."""
import json
import sqlite3
import time
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from fastapi import APIRouter,Depends,HTTPException,Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel,Field
from .db import db,audit
from .flow import validity
from .security import decrypt,encrypt
from .segmentation import tags_for,labeled,TAG_LABELS
from .master import master_customer_ids

TZ=ZoneInfo('America/Sao_Paulo')
TABLES={'customers','orders','plans','trials','apps','audit','tickets'}

def plain(row):
    data=dict(row)
    for key in ['access','response','activation_data']:
        data.pop(key,None)
    if 'delivery_content' in data:
        data['has_delivery_content']=bool(data.pop('delivery_content'))
    return data

def customer_status(row):
    if not row['ever_client']:
        return 'prospect'
    v=validity(row['expires'])
    return 'active' if v is True else 'expired' if v is False else 'unknown'

def expiring_soon(row):
    if customer_status(row)!='active':return False
    value=row['expires']
    try:date=datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        for fmt in ['%d/%m/%Y %H:%M:%S','%d/%m/%Y']:
            try:date=datetime.strptime(value,fmt);break
            except ValueError:continue
        else:return False
    date=date if date.tzinfo else date.replace(tzinfo=TZ)
    return date.timestamp()<=time.time()+7*86400

def base(table):
    if table=='orders':
        return 'SELECT o.*,c.name,c.phone,c.email,coalesce(p.tier,a.name,p.service) AS service,p.days,p.devices,d.status AS delivery_status,d.detail AS delivery_detail FROM orders o JOIN customers c ON c.id=o.customer_id LEFT JOIN plans p ON p.id=o.plan_id LEFT JOIN apps a ON a.id=o.app_id LEFT JOIN deliveries d ON d.order_id=o.id'
    if table=='trials':
        return 'SELECT t.id,t.customer_id,t.kind,t.status,t.expires,t.created,t.context,t.archived,c.name,c.phone FROM trials t JOIN customers c ON c.id=t.customer_id'
    if table=='tickets':
        return 'SELECT t.*,c.name,c.phone,coalesce(v.paused,0) AS paused,v.state AS conversation_state FROM tickets t LEFT JOIN customers c ON c.id=t.customer_id LEFT JOIN conversations v ON v.channel=t.channel AND v.peer=t.peer'
    return 'SELECT * FROM '+table

def decorate(table,rows,c=None):
    masters=master_customer_ids(c) if table=='customers' and c is not None else set()
    result=[]
    for row in rows:
        r=plain(row)
        if table=='customers':
            r['customer_status']=customer_status(r)
            r['is_master']=r['id'] in masters
            if c is not None:r['tags']=labeled(tags_for(c,r))
        if table=='tickets':
            state=json.loads(r.pop('conversation_state',None) or '{}')
            r['handling']='closed' if r['status']=='closed' else 'human' if r['paused'] else 'ai' if state.get('await') in ['support_problem','ai_pending'] else 'bot'
        if table=='trials':
            context=json.loads(r.pop('context','{}') or '{}')
            r.update(device=context.get('trial_device',''),app_name=context.get('app_name',''),brand=context.get('brand',''))
        result.append(r)
    return result

def register(app,require_admin):
    router=APIRouter(prefix='/api/ui',dependencies=[Depends(require_admin)])

    class Attendance(BaseModel):
        active: bool

    @router.get('/services')
    def services():
        with db() as c:
            return {'channels':[dict(r) for r in c.execute('SELECT x.channel,x.enabled,x.attendance,coalesce(y.status,"offline") AS status,coalesce(y.updated,0) AS updated FROM channel_controls x LEFT JOIN connections y ON x.channel=y.channel')], 'marketing_enabled':False}

    @router.post('/services/{channel}/attendance')
    def attendance(channel:str,body:Attendance,s=Depends(require_admin)):
        if channel not in ['whatsapp','telegram']:raise HTTPException(404)
        with db() as c:
            c.execute('UPDATE channel_controls SET attendance=? WHERE channel=?',(int(body.active),channel))
            audit(c,str(s['admin_id']),'attendance_resumed' if body.active else 'attendance_paused',channel)
        return {'ok':True,'active':body.active}

    @router.post('/customers/bulk-archive')
    def bulk_archive_customers(body:dict,s=Depends(require_admin)):
        ids=body.get('ids')
        if (body.get('confirmed') is not True or type(body.get('archived')) is not bool
            or body.get('segment') not in ['clients','contacts','all'] or not isinstance(ids,list)
            or not 1<=len(ids)<=25 or any(type(i) is not int or i<=0 for i in ids)
            or len(set(ids))!=len(ids)):
            raise HTTPException(422,'Selecione de 1 a 25 cadastros e confirme a ação')
        marks=','.join('?' for _ in ids)
        archived=body['archived']
        with db() as c:
            # Lock before checking: a simultaneous promotion to client must not be hidden.
            c.execute('BEGIN IMMEDIATE')
            found=c.execute(f'SELECT id,ever_client,archived FROM customers WHERE id IN ({marks})',ids).fetchall()
            masters=master_customer_ids(c)
            def wrong_segment(r):
                if r['id'] in masters:return True
                return body['segment']!='all' and bool(r['ever_client'])!=(body['segment']=='clients')
            if len(found)!=len(ids) or any(wrong_segment(r) or bool(r['archived'])==archived for r in found):
                raise HTTPException(409,'A lista mudou. Atualize a página e selecione os cadastros novamente')
            c.execute(f'UPDATE customers SET archived=? WHERE id IN ({marks})',[int(archived),*ids])
            if archived:
                c.execute(f'UPDATE marketing_consents SET status="opted_out",source="Cadastro excluído da lista pelo administrador",updated=? WHERE customer_id IN ({marks})',[time.time(),*ids])
            for cid in ids:
                audit(c,str(s['admin_id']),'customer_archived' if archived else 'customer_restored',cid)
        return {'ok':True,'changed':len(ids)}

    @router.post('/orders/bulk-archive')
    def bulk_archive_orders(body:dict,s=Depends(require_admin)):
        ids=body.get('ids')
        if (body.get('confirmed') is not True or type(body.get('archived')) is not bool
            or not isinstance(ids,list) or not 1<=len(ids)<=25
            or any(type(i) is not int or i<=0 for i in ids) or len(set(ids))!=len(ids)):
            raise HTTPException(422,'Selecione de 1 a 25 pedidos e confirme a ação')
        archived=body['archived'];marks=','.join('?' for _ in ids)
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            found=c.execute(f'SELECT id,status,archived FROM orders WHERE id IN ({marks})',ids).fetchall()
            if len(found)!=len(ids) or any(bool(r['archived'])==archived or (archived and r['status'] not in ['cancelled','fulfilled']) for r in found):
                raise HTTPException(409,'Selecione somente pedidos cancelados ou entregues e atualize a lista se necessário')
            c.execute(f'UPDATE orders SET archived=? WHERE id IN ({marks})',[int(archived),*ids])
            for oid in ids:audit(c,str(s['admin_id']),'order_archived' if archived else 'order_restored',oid)
        return {'ok':True,'changed':len(ids)}

    @router.post('/customer/{cid}/archive')
    def archive_customer(cid:int,body:dict,s=Depends(require_admin)):
        with db() as c:
            if not c.execute('SELECT 1 FROM customers WHERE id=?',(cid,)).fetchone():raise HTTPException(404)
            archived=bool(body.get('archived',True))
            c.execute('UPDATE customers SET archived=? WHERE id=?',(int(archived),cid))
            if archived:c.execute('UPDATE marketing_consents SET status="opted_out",source="Cadastro excluído da lista pelo administrador",updated=? WHERE customer_id=?',(time.time(),cid))
            audit(c,str(s['admin_id']),'customer_archived' if archived else 'customer_restored',cid)
        return {'ok':True}

    @router.get('/trial/{tid}')
    def trial_detail(tid:int,s=Depends(require_admin)):
        with db() as c:
            r=c.execute('SELECT t.*,c.name,c.phone FROM trials t JOIN customers c ON c.id=t.customer_id WHERE t.id=?',(tid,)).fetchone()
            if not r:raise HTTPException(404)
            d=dict(r);d['response']=decrypt(r['response']) if r['response'] else ''
            d['attempts']=[dict(a) for a in c.execute('SELECT id,kind,status,created,finished,detail FROM trial_attempts WHERE trial_id=? ORDER BY id',(tid,))]
            audit(c,str(s['admin_id']),'trial_details_viewed',tid)
            return JSONResponse(d,headers={'Cache-Control':'no-store'})

    @router.get('/master-trials')
    def master_trials():
        with db() as c:
            rows=c.execute('SELECT id,channel,peer,kind,status,created,finished,detail FROM master_trials ORDER BY id DESC LIMIT 100').fetchall()
            return JSONResponse({'items':[dict(r) for r in rows]},headers={'Cache-Control':'no-store'})

    @router.post('/trials/archive-not-generated')
    def archive_not_generated(body:dict,s=Depends(require_admin)):
        if body.get('confirmed') is not True:raise HTTPException(422,'Confirme o arquivamento dos registros não gerados')
        with db() as c:
            changed=c.execute('UPDATE trials SET archived=1 WHERE status="not_generated" AND archived=0 AND response="" AND NOT EXISTS (SELECT 1 FROM trial_attempts a WHERE a.trial_id=trials.id AND a.status="generated")').rowcount
            audit(c,str(s['admin_id']),'trials_non_generated_archived',changed)
        return {'ok':True,'archived':changed}

    @router.post('/trial/{tid}/manage')
    def manage_trial(tid:int,body:dict,s=Depends(require_admin)):
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            r=c.execute('SELECT * FROM trials WHERE id=?',(tid,)).fetchone()
            if not r:raise HTTPException(404)
            if r['status']=='requesting':raise HTTPException(409,'Solicitação em andamento. Aguarde a resposta para evitar conflito.')
            action=body.get('action')
            if action=='archive':
                if r['status']!='not_generated':raise HTTPException(409,'Confira primeiro que nenhum acesso foi gerado antes de limpar a lista')
                if body.get('confirmed') is not True:raise HTTPException(422,'Confirme o arquivamento com histórico preservado')
                c.execute('UPDATE trials SET archived=1 WHERE id=?',(tid,))
            elif action=='restore':
                c.execute('UPDATE trials SET archived=0 WHERE id=?',(tid,))
            elif action=='not_generated':
                if r['status'] not in ['review','reserved']:raise HTTPException(409,'Somente tentativas sem confirmação podem ser conferidas desta forma')
                customer=c.execute('SELECT ever_client FROM customers WHERE id=?',(r['customer_id'],)).fetchone()
                received=r['response'] or c.execute('SELECT 1 FROM trial_attempts WHERE trial_id=? AND status="generated"',(tid,)).fetchone()
                if received or (customer and customer['ever_client']):raise HTTPException(409,'Há acesso recebido ou histórico de cliente. Não é permitido liberar outro teste')
                reason=str(body.get('reason','')).strip()
                if body.get('confirmed_no_generation') is not True or not 8<=len(reason)<=500:
                    raise HTTPException(422,'Confirme a consulta ao fornecedor e registre o resultado da conferência (8–500 caracteres)')
                now=time.time()
                c.execute('INSERT INTO trial_attempts(trial_id,kind,status,created,finished,detail) VALUES(?,?,?,?,?,?)',(tid,r['kind'],'not_generated',r['created'],now,'Conferência administrativa: '+reason))
                c.execute('UPDATE trials SET status="not_generated" WHERE id=?',(tid,))
                c.execute('UPDATE tickets SET status="closed" WHERE customer_id=? AND category IN ("Teste","Conferência de teste") AND status="open"',(r['customer_id'],))
                # Retoma somente conversas pausadas por conferência de teste, não outros atendimentos.
                c.execute('UPDATE conversations SET paused=0,state="{}" WHERE (channel,peer) IN (SELECT channel,peer FROM tickets WHERE customer_id=? AND category="Conferência de teste") AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.channel=conversations.channel AND t.peer=conversations.peer AND t.status="open")',(r['customer_id'],))
                c.execute('UPDATE conversations SET state="{}" WHERE paused=0 AND (channel,peer) IN (SELECT channel,peer FROM identities WHERE customer_id=?)',(r['customer_id'],))
            elif action=='close':c.execute('UPDATE trials SET status="expired",expires=? WHERE id=?',(datetime.now(TZ).isoformat(),tid))
            elif action=='record':
                if r['status']!='review':raise HTTPException(409,'Use apenas em um teste aguardando conferência')
                text=str(body.get('access','')).strip();expires=str(body.get('expires',''))
                if not 5<=len(text)<=10000 or validity(expires) is None:raise HTTPException(422,'Informe os dados reais e um vencimento válido')
                c.execute('UPDATE trials SET status="generated",response=?,expires=? WHERE id=?',(encrypt(text),expires,tid))
                c.execute('INSERT INTO trial_attempts(trial_id,kind,status,created,finished,detail) VALUES(?,?,"generated",?,?,"admin_recorded_credentials")',(tid,r['kind'],r['created'],time.time()))
            else:raise HTTPException(422,'Ação inválida')
            audit(c,str(s['admin_id']),'trial_'+action,tid)
        return {'ok':True}

    @router.get('/services/{channel}/activity')
    def service_activity(channel:str):
        if channel not in ['whatsapp','telegram']:raise HTTPException(404)
        with db() as c:
            return {'counts':{r['status']:r['n'] for r in c.execute('SELECT status,count(*) AS n FROM outbox WHERE channel=? AND connection_id=0 GROUP BY status',(channel,))},'items':[dict(r) for r in c.execute('SELECT id,peer,status,attempts,created FROM outbox WHERE channel=? AND connection_id=0 ORDER BY id DESC LIMIT 50',(channel,))]}

    @router.get('/tags')
    def tag_list():
        return {'tags':[{'key':k,'label':v} for k,v in TAG_LABELS.items()]}

    @router.get('/overview')
    def overview():
        with db() as c:
            masters=master_customer_ids(c)
            customers=[dict(r) for r in c.execute('SELECT id,name,email,phone,plan,expires,ever_client FROM customers WHERE archived=0 AND ever_client=1') if r['id'] not in masters]
            today=datetime.now(TZ).replace(hour=0,minute=0,second=0,microsecond=0)
            begin=today-timedelta(days=29)
            series=[{'date':(begin+timedelta(days=i)).date().isoformat(),'amount':0} for i in range(30)]
            # Mesmo critério da receita: aprovado OU entregue. Data do pedido, não data bancária.
            for r in c.execute('SELECT created,amount FROM orders WHERE status IN ("paid","fulfilled") AND created>=?',(begin.timestamp(),)):
                day=(datetime.fromtimestamp(r['created'],TZ).date()-begin.date()).days
                if 0<=day<30:series[day]['amount']+=r['amount']
            distribution={}
            active=expired=soon=0
            for r in customers:
                status=customer_status(r)
                active+=status=='active';expired+=status=='expired'
                if status=='active':
                    soon+=expiring_soon(r)
                    name=r['plan'] or 'Plano não informado'
                    distribution[name]=distribution.get(name,0)+1
            return {'customers':len(customers),'active':active,'expired':expired,'expiring':soon,'review':c.execute('SELECT count(*) FROM orders WHERE status="review"').fetchone()[0],'tickets':c.execute('SELECT count(*) FROM tickets WHERE status="open"').fetchone()[0],'series':series,'revenue':sum(r['amount'] for r in series),'recent':sorted(customers,key=lambda r:r['id'],reverse=True)[:5],'distribution':distribution,'connections':[dict(r) for r in c.execute('SELECT channel,status,updated FROM connections')],'delivery_errors':c.execute('SELECT count(*) FROM outbox WHERE status="failed"').fetchone()[0]}

    @router.get('/list/{table}')
    def listing(table:str,q:str=Query('',max_length=200),status:str='',start:str='',end:str='',limit:int=Query(25,ge=1,le=100),offset:int=Query(0,ge=0),segment:str=Query('all',pattern='^(all|clients|contacts)$'),tags:str=Query('',max_length=500)):
        if table not in TABLES:raise HTTPException(404)
        with db() as c:
            sql='SELECT * FROM ('+base(table)+') AS records'
            conditions=[];params=[]
            counts=None
            if table=='customers':
                # Dono/Master (perfil) nunca aparece em Todos/Clientes/Interessados.
                masters=master_customer_ids(c)
                counts={'all':0,'clients':0,'contacts':0,'archived':0}
                for r in c.execute('SELECT id,ever_client,archived FROM customers'):
                    if r['id'] in masters:
                        pass  # dono/Master: fora de todas as contagens
                    elif r['archived']:counts['archived']+=1
                    else:
                        counts['all']+=1
                        counts['clients' if r['ever_client'] else 'contacts']+=1
                conditions.append('archived=?');params.append(int(status=='archived'))
                if masters:
                    conditions.append('id NOT IN ('+','.join('?' for _ in masters)+')');params.extend(sorted(masters))
                if segment in ('clients','contacts'):conditions.append('ever_client=?');params.append(int(segment=='clients'))
            if table in ['trials','orders']:
                conditions.append('archived=?');params.append(int(status=='archived'))
            searches={'customers':['name','phone','email','plan'],'orders':['name','phone','service','id'],'trials':['name','phone','kind','id'],'plans':['tier','service','devices','days'],'apps':['name','brands'],'tickets':['name','phone','category','summary','id'],'audit':['actor','action','target']}
            if q:
                conditions.append('('+' OR '.join('cast('+f+' as text) LIKE ? ESCAPE "\\"' for f in searches[table])+')')
                term='%'+q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
                params.extend([term]*len(searches[table]))
            if status and table in ['orders','trials','tickets'] and not (table in ['trials','orders'] and status=='archived'):
                conditions.append('status=?');params.append(status)
            if status and table in ['plans','apps']:
                conditions.append('active=?');params.append(int(status=='active'))
            for value,op in [(start,'>='),(end,'<')]:
                if value and table in ['orders','trials','tickets','audit']:
                    try:d=datetime.strptime(value,'%Y-%m-%d').replace(tzinfo=TZ)+(timedelta(days=1) if op=='<' else timedelta())
                    except ValueError:raise HTTPException(422,'Data inválida')
                    conditions.append('created'+op+'?');params.append(d.timestamp())
            if conditions:sql+=' WHERE '+' AND '.join(conditions)
            # Datas de clientes podem ser ISO ou formato do fornecedor; calculamos status em Python.
            wanted=[t.strip() for t in tags.split(',') if t.strip()][:12] if table=='customers' else []
            if table=='customers' and (status or wanted):
                data=decorate(table,c.execute(sql+' ORDER BY id DESC',params).fetchall(),c)
                if wanted:data=[r for r in data if all(t in {x['key'] for x in r.get('tags',[])} for t in wanted)]
                if status=='trial':
                    ids={r[0] for r in c.execute('SELECT customer_id FROM trials')}
                    data=[r for r in data if r['id'] in ids and not r['ever_client']]
                elif status=='no_trial':
                    ids={r[0] for r in c.execute('SELECT customer_id FROM trials')}
                    data=[r for r in data if r['id'] not in ids]
                elif status=='archived':pass
                elif status=='expiring':data=[r for r in data if expiring_soon(r)]
                elif status:data=[r for r in data if r['customer_status']==status]
                return {'items':data[offset:offset+limit],'total':len(data),'counts':counts}
            total=c.execute('SELECT count(*) FROM ('+sql+')',params).fetchone()[0]
            rows=c.execute(sql+' ORDER BY id DESC LIMIT ? OFFSET ?',params+[limit,offset]).fetchall()
            return {'items':decorate(table,rows,c if table=='customers' else None),'total':total,'counts':counts}

    @router.get('/search')
    def search(q:str=Query('',max_length=200)):
        if len(q.strip())<2:return {'items':[]}
        term='%'+q.strip().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
        with db() as c:
            masters=master_customer_ids(c)
            results=[]
            for table,fields in [('customers',['name','phone','email']),('orders',['id','name','phone']),('trials',['id','name','phone'])]:
                rows=c.execute('SELECT * FROM ('+base(table)+') WHERE '+' OR '.join('cast('+f+' as text) LIKE ? ESCAPE "\\"' for f in fields)+' ORDER BY id DESC LIMIT 8',[term]*len(fields)).fetchall()
                for r in rows:
                    if (table=='customers' and r['id'] in masters) or (table in ('orders','trials') and r['customer_id'] in masters):continue
                    results.append({'page':table,'id':r['id'],'title':r['name'] if table=='customers' else ('Pedido' if table=='orders' else 'Teste')+' #'+str(r['id']),'subtitle':('Cliente · ' if r['ever_client'] else 'Interessado · ')+r['phone'] if table=='customers' else r['name']+' · '+r['status']})
            return {'items':results}

    @router.get('/customer/{customer_id}')
    def customer(customer_id:int):
        with db() as c:
            r=c.execute('SELECT * FROM customers WHERE id=?',(customer_id,)).fetchone()
            if not r:raise HTTPException(404)
            return {'customer':decorate('customers',[r],c)[0],'orders':decorate('orders',c.execute('SELECT * FROM ('+base('orders')+') WHERE customer_id=? ORDER BY id DESC LIMIT 30',(customer_id,)).fetchall()),'trials':decorate('trials',c.execute('SELECT * FROM ('+base('trials')+') WHERE customer_id=?',(customer_id,)).fetchall()),'tickets':decorate('tickets',c.execute('SELECT * FROM ('+base('tickets')+') WHERE customer_id=? ORDER BY id DESC LIMIT 30',(customer_id,)).fetchall())}

    @router.get('/order/{order_id}')
    def order(order_id:int,s=Depends(require_admin)):
        with db() as c:
            r=c.execute('SELECT * FROM ('+base('orders')+') WHERE id=?',(order_id,)).fetchone()
            if not r:raise HTTPException(404)
            data=plain(r)
            data['activation_data']=decrypt(r['activation_data']) if r['activation_data'] else ''
            if r['activation_data']:audit(c,str(s['admin_id']),'activation_details_viewed',order_id)
            return JSONResponse(data,headers={'Cache-Control':'no-store'})

    @router.get('/ticket/{ticket_id}')
    def ticket(ticket_id:int):
        with db() as c:
            r=c.execute('SELECT * FROM ('+base('tickets')+') WHERE id=?',(ticket_id,)).fetchone()
            if not r:raise HTTPException(404)
            return {'ticket':decorate('tickets',[r])[0],'messages':[dict(m) for m in c.execute('SELECT direction,text,created FROM support_messages WHERE ticket_id=? ORDER BY id',(ticket_id,))]}

    @router.get('/notifications')
    def notifications(s=Depends(require_admin)):
        with db() as c:
            items=[]
            for r in c.execute('SELECT o.id,o.status,o.created,c.name FROM orders o JOIN customers c ON c.id=o.customer_id WHERE o.status IN ("review","paid") ORDER BY o.id DESC LIMIT 25'):
                items.append({'key':f'order:{r["id"]}:{r["status"]}','kind':'pix','title':'Conferir Pix' if r['status']=='review' else 'Entregar acesso','detail':r['name']+' · Pedido #'+str(r['id']),'page':'orders','id':r['id'],'created':r['created']})
            for r in c.execute('SELECT t.id,t.category,t.summary,t.created,COALESCE(c.name,"") AS customer FROM tickets t LEFT JOIN customers c ON c.id=t.customer_id WHERE t.status="open" ORDER BY t.id DESC LIMIT 25'):
                items.append({'key':f'ticket:{r["id"]}','kind':'ticket','title':'Solicitação aguardando você','detail':((r['customer']+' · ') if r['customer'] else '')+(r['summary'] or r['category'])+' · #'+str(r['id']),'page':'tickets','id':r['id'],'created':r['created']})
            errors=c.execute('SELECT count(*) FROM outbox WHERE status="failed"').fetchone()[0]
            if errors:items.append({'key':'delivery:'+str(errors),'kind':'alert','title':'Falha de entrega','detail':f'{errors} mensagem(ns) não entregue(s). Confira os workers.','page':'connections','id':0,'created':0})
            items.sort(key=lambda x:x['created'] or 0,reverse=True)
            read={r[0] for r in c.execute('SELECT item_key FROM notification_reads WHERE admin_id=?',(s['admin_id'],))}
            for item in items:item['read']=item['key'] in read
            return {'items':items,'unread':sum(not r['read'] for r in items)}

    class ReadItems(BaseModel):
        keys:list[str]=Field(max_length=60)

    @router.post('/notifications/read')
    def mark_read(body:ReadItems,s=Depends(require_admin)):
        with db() as c:
            for key in body.keys:
                if len(key)>100:raise HTTPException(422)
                c.execute('INSERT OR IGNORE INTO notification_reads(admin_id,item_key) VALUES(?,?)',(s['admin_id'],key))
        return {'ok':True}


    @router.get('/tutorials')
    def tutorials_list():
        from .tutorials import list_tutorials,TOPICS,CATEGORIES,KINDS
        with db() as c:
            return {'items':list_tutorials(c),'topics':TOPICS,'categories':CATEGORIES,'kinds':KINDS}

    @router.post('/tutorials')
    def tutorials_create(body:dict,s=Depends(require_admin)):
        from .tutorials import create_tutorial
        try:
            with db() as c:
                item=create_tutorial(c,body or {})
                audit(c,s.get('email','admin'),'tutorial_create',item['id'])
            return {'ok':True,'item':item}
        except ValueError as e:
            raise HTTPException(422,str(e))

    @router.put('/tutorials/{tid}')
    def tutorials_update(tid:int,body:dict,s=Depends(require_admin)):
        from .tutorials import update_tutorial
        try:
            with db() as c:
                item=update_tutorial(c,tid,body or {})
                if not item:raise HTTPException(404,'Tutorial não encontrado.')
                audit(c,s.get('email','admin'),'tutorial_update',tid)
            return {'ok':True,'item':item}
        except ValueError as e:
            raise HTTPException(422,str(e))

    @router.post('/tutorials/{tid}/toggle')
    def tutorials_toggle(tid:int,s=Depends(require_admin)):
        from .tutorials import update_tutorial
        with db() as c:
            row=c.execute('SELECT active FROM tutorials WHERE id=?',(tid,)).fetchone()
            if not row:raise HTTPException(404,'Tutorial não encontrado.')
            item=update_tutorial(c,tid,{'active':0 if row['active'] else 1})
            audit(c,s.get('email','admin'),'tutorial_toggle',tid)
        return {'ok':True,'item':item}

    app.include_router(router)
