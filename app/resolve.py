"""v2.5.4 · Encerramento de atendimento humano e comandos internos da equipe.

Os comandos começam com # e só são aceitos de contatos Master verificados
(número do WhatsApp entregue pelo worker ou ID pessoal do Telegram).
Eles são enviados na conversa privada do Master com o bot, então o cliente
nunca vê o comando. O texto digitado por clientes nunca concede acesso.
"""
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from .db import setting, queue, audit

DEFAULT_RESOLVED_MESSAGE=(
    '✅ *Atendimento finalizado*\n\n'
    'Olá, {nome}! Sua solicitação foi concluída pela nossa equipe.\n'
    'Obrigado por escolher a Shelby Systems. Foi um prazer atender você! 💙\n\n'
    'Se precisar de algo mais, é só enviar *menu* que o Shelby, nosso assistente virtual, está pronto para ajudar.'
)

COMMAND_HELP=(
    '🛠 *Comandos da equipe*\n'
    '#abertos · lista os atendimentos abertos\n'
    '#resolver 12 · encerra o atendimento #12, envia a mensagem de encerramento e devolve a conversa ao bot\n'
    '#resolver 12 sem aviso · encerra sem enviar mensagem ao cliente\n'
    '#assumir 12 · você assume o atendimento #12 e a IA fica em silêncio nessa conversa\n'
    '#retomar 12 · devolve a conversa ao bot sem encerrar\n'
    '\n👥 *Clientes*\n'
    '#cliente 62999998888 · ficha do cliente (plano, validade, pagamentos, atendimentos)\n'
    '#buscar Maria · procura clientes pelo nome (até 10)\n'
    '#vencendo · planos que vencem nos próximos 3 dias\n'
    '#vencidos · planos que venceram nos últimos 30 dias\n'
    '#bloquear 62999998888 · o bot passa a ignorar esse cliente (1 aviso educado)\n'
    '#desbloquear 62999998888 · libera o cliente de novo\n'
    '#msg 62999998888 Olá! Seu acesso foi renovado. · envia uma mensagem ao cliente\n'
    '\n💳 *Pedidos*\n'
    '#pedidos · pedidos aguardando Pix ou conferência\n'
    '#aprovar 15 · confirma o pagamento do pedido #15 (igual ao painel)\n'
    '#recusar 15 · cancela o pedido #15 e avisa o cliente\n'
    '#resumo · vendas de hoje e do mês, clientes ativos, testes e atendimentos\n'
    '\n#comandos · mostra esta ajuda\n'
    'Telefone pode ir com ou sem 55, com ou sem formatação.\n\n'
    'Os comandos só funcionam no seu chat Master com o bot. O cliente não vê nada.'
)

def resolved_message(c,ticket):
    template=setting(c,'ticket_resolved_message') or DEFAULT_RESOLVED_MESSAGE
    name='cliente'
    if ticket['customer_id']:
        row=c.execute('SELECT name FROM customers WHERE id=?',(ticket['customer_id'],)).fetchone()
        if row and row['name'] and row['name']!='Cliente':name=row['name'].split()[0][:40]
    return template.replace('{nome}',name).replace('{atendimento}','#'+str(ticket['id']))[:1000]

def close_ticket(c,ticket,actor,notify_client=True):
    """Fecha o atendimento, libera o bot e, se pedido, envia a mensagem profissional."""
    already=ticket['status']=='closed'
    c.execute('UPDATE tickets SET status="closed" WHERE id=?',(ticket['id'],))
    c.execute('UPDATE conversations SET paused=0,state="{}" WHERE channel=? AND peer=? AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.channel=conversations.channel AND t.peer=conversations.peer AND t.status="open")',(ticket['channel'],ticket['peer']))
    sent=False
    if notify_client and not already and ticket['channel'] in ('whatsapp','telegram'):
        text=resolved_message(c,ticket)
        queue(c,ticket['channel'],ticket['peer'],text,kind='support')
        c.execute('INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,"outgoing",?,?)',(ticket['id'],text,time.time()))
        sent=True
    audit(c,actor,'ticket_close',ticket['id'])
    return sent

def assume_ticket(c,ticket,actor):
    """A equipe assumiu: silencia a IA neste chamado e mantém o bot pausado."""
    c.execute('UPDATE tickets SET assumed=1 WHERE id=?',(ticket['id'],))
    c.execute('UPDATE conversations SET paused=1 WHERE channel=? AND peer=?',(ticket['channel'],ticket['peer']))
    audit(c,actor,'ticket_assume',ticket['id'])

COMMANDS=['resolver','resolvido','abertos','retomar','assumir','comandos','ajuda','cliente','buscar','vencendo','vencidos',
          'bloquear','desbloquear','msg','pedidos','aprovar','recusar','resumo']

def is_command(text):
    return bool(re.match(r'^\s*#('+'|'.join(COMMANDS)+r')\b',text or '',re.I))

def run_command(c,text,actor):
    """Executa um comando da equipe e devolve a resposta para o próprio Master."""
    m=re.match(r'^\s*#(\w+)\s*(.*)$',text.strip(),re.S)
    cmd,rest=m.group(1).casefold(),m.group(2).strip()
    if cmd in ('comandos','ajuda'):
        return COMMAND_HELP
    if cmd in CUSTOMER_COMMANDS:
        return CUSTOMER_COMMANDS[cmd](c,rest,actor)
    if cmd=='abertos':
        rows=c.execute('SELECT t.id,t.category,t.channel,t.peer,cu.name,cu.phone FROM tickets t LEFT JOIN customers cu ON cu.id=t.customer_id WHERE t.status="open" ORDER BY t.id DESC LIMIT 15').fetchall()
        if not rows:return '✅ Nenhum atendimento aberto. Tudo em dia!'
        lines=[f"#{r['id']} · {(r['name'] or 'Cliente')[:30]} · {r['category']} · {r['channel']}" for r in rows]
        return '📋 *Atendimentos abertos*\n'+'\n'.join(lines)+'\n\nPara encerrar: #resolver número'
    num=re.match(r'#?(\d{1,9})\b',rest)
    if not num:
        return '⚠️ Informe o número do atendimento. Exemplo: #'+cmd+' 12\nEnvie #abertos para ver a lista.'
    ticket=c.execute('SELECT * FROM tickets WHERE id=?',(int(num.group(1)),)).fetchone()
    if not ticket:
        return f'⚠️ Atendimento #{num.group(1)} não encontrado. Envie #abertos para ver a lista.'
    if cmd=='assumir':
        if ticket['status']=='closed':
            return f"ℹ️ O atendimento #{ticket['id']} já estava resolvido."
        assume_ticket(c,ticket,actor)
        return f"🙋 Você assumiu o atendimento #{ticket['id']}. A IA ficou em silêncio nessa conversa e o bot continua pausado. Ao terminar, envie #resolver {ticket['id']}."
    if cmd=='retomar':
        c.execute('UPDATE conversations SET paused=0,state="{}" WHERE channel=? AND peer=?',(ticket['channel'],ticket['peer']))
        audit(c,actor,'ticket_resume',ticket['id'])
        return f"🤖 Bot retomado no atendimento #{ticket['id']}. O chamado continua aberto."
    if ticket['status']=='closed':
        return f"ℹ️ O atendimento #{ticket['id']} já estava resolvido."
    silent=bool(re.search(r'sem\s+aviso|silencioso',rest,re.I))
    sent=close_ticket(c,ticket,actor,notify_client=not silent)
    return f"✅ Atendimento #{ticket['id']} resolvido. "+('Mensagem de encerramento enviada ao cliente e bot reativado.' if sent else 'Bot reativado, sem aviso ao cliente.')


# ---------------------------------------------------------------- v2.5.4 · comandos de clientes e pedidos
TZ=ZoneInfo('America/Sao_Paulo')
STATUS={'awaiting_payment':'⏳ aguardando Pix','review':'🔎 em conferência','paid':'✅ pago','fulfilled':'✅ entregue','cancelled':'❌ cancelado'}

def _money(cents):
    return f'R$ {int(cents or 0)/100:.2f}'.replace('.',',')

def phone_candidates(raw):
    """Aceita 62999998888, 5562999998888, +55 (62) 99999-8888 e a variação sem o 9."""
    d=re.sub(r'\D','',str(raw or ''))
    if not 10<=len(d)<=15:return []
    base=[d] if d.startswith('55') and len(d)>=12 else ['55'+d,d]
    out=[]
    for p in base:
        for v in (p,):
            out.append(v)
            if v.startswith('55') and len(v)==13 and v[4]=='9':out.append(v[:4]+v[5:])
            elif v.startswith('55') and len(v)==12:out.append(v[:4]+'9'+v[4:])
    return list(dict.fromkeys(out))

def find_by_phone(c,raw):
    for p in phone_candidates(raw):
        row=c.execute('SELECT * FROM customers WHERE phone=? OR contact_phone=? ORDER BY ever_client DESC,id LIMIT 1',(p,p)).fetchone()
        if row:return row
    return None

def _phone_arg(rest):
    m=re.match(r'^([+()\d][\d\s().+-]{8,22}\d)\s*(.*)$',rest,re.S)
    return (m.group(1),m.group(2).strip()) if m else ('',rest)

def _situation(customer):
    from .flow import validity
    if not customer['ever_client']:return 'sem plano'
    v=validity(customer['expires'])
    return 'ativo' if v else 'vencido' if v is False else 'a confirmar'

def _not_found(raw):
    return f'⚠️ Não encontrei cliente com o telefone {raw or "(vazio)"}. Envie com DDD, por exemplo: #cliente 62999998888'

def cmd_cliente(c,rest,actor):
    raw,_=_phone_arg(rest)
    cu=find_by_phone(c,raw)
    if not cu:return _not_found(raw)
    from .textsafe import readable_phone
    orders=c.execute('SELECT id,amount,status FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT 3',(cu['id'],)).fetchall()
    tickets=c.execute('SELECT id,category FROM tickets WHERE customer_id=? AND status="open" ORDER BY id DESC LIMIT 5',(cu['id'],)).fetchall()
    lines=[f"👤 *{cu['name'] or 'Cliente'}*",f"📱 {readable_phone(cu['phone'] or cu['contact_phone']) or 'sem telefone'}",
           f"📦 Plano: {cu['plan'] or '—'} · {cu['devices'] or 1} dispositivo(s)",f"📅 Validade: {cu['expires'] or '—'} ({_situation(cu)})",
           '💳 Últimos pagamentos: '+('; '.join(f"#{o['id']} {_money(o['amount'])} {STATUS.get(o['status'],o['status'])}" for o in orders) if orders else '💳 Últimos pagamentos: nenhum'),
           '🛠 Atendimentos abertos: '+(', '.join(f"#{t['id']} ({t['category']})" for t in tickets) if tickets else 'nenhum'),
           '🚫 Bloqueado: '+('sim' if cu['blocked'] else 'não')]
    return '\n'.join(lines)

def cmd_buscar(c,rest,actor):
    term=rest.strip()
    if len(term)<2:return '⚠️ Informe parte do nome. Exemplo: #buscar Maria'
    rows=c.execute('SELECT * FROM customers WHERE name LIKE ? ORDER BY ever_client DESC,name LIMIT 10',('%'+term.replace('%','')+'%',)).fetchall()
    if not rows:return f'🔎 Nenhum cliente encontrado com "{term[:40]}".'
    return f'🔎 *Clientes com "{term[:40]}"*\n'+'\n'.join(f"• {r['name'][:30]} · {r['phone'] or r['contact_phone'] or 'sem telefone'} · {r['plan'] or 'sem plano'} · {_situation(r)}" for r in rows)+'\n\nFicha completa: #cliente telefone'

def _expiring(c,start,end):
    from .client_area import parse_expiry
    out=[]
    for r in c.execute('SELECT * FROM customers WHERE ever_client=1 AND expires!="" AND coalesce(archived,0)=0'):
        ts=parse_expiry(r['expires'])
        if ts and start<=ts<end:out.append((ts,r))
    return sorted(out,key=lambda x:x[0])

def cmd_vencendo(c,rest,actor):
    rows=_expiring(c,time.time(),time.time()+3*86400)
    if not rows:return '✅ Nenhum plano vence nos próximos 3 dias.'
    return '⏰ *Vencem nos próximos 3 dias*\n'+'\n'.join(f"• {r['name'][:30]} · {r['phone'] or r['contact_phone'] or '—'} · {datetime.fromtimestamp(ts,TZ).strftime('%d/%m %H:%M')}" for ts,r in rows[:30])

def cmd_vencidos(c,rest,actor):
    rows=_expiring(c,time.time()-30*86400,time.time())
    if not rows:return '✅ Nenhum plano venceu nos últimos 30 dias.'
    return '⚠️ *Vencidos nos últimos 30 dias*\n'+'\n'.join(f"• {r['name'][:30]} · {r['phone'] or r['contact_phone'] or '—'} · venceu {datetime.fromtimestamp(ts,TZ).strftime('%d/%m')}" for ts,r in reversed(rows[-30:]))

def _block(c,rest,actor,value):
    raw,_=_phone_arg(rest)
    cu=find_by_phone(c,raw)
    if not cu:return _not_found(raw)
    c.execute('UPDATE customers SET blocked=? WHERE id=?',(value,cu['id']))
    c.execute('DELETE FROM settings WHERE key=?',(f'blocked_notice:{cu["id"]}',))
    audit(c,actor,'customer_block' if value else 'customer_unblock',cu['id'])
    return (f"🚫 {cu['name']} foi bloqueado. O bot envia um único aviso educado e passa a ignorar esse contato. Para liberar: #desbloquear {cu['phone'] or raw}"
            if value else f"✅ {cu['name']} foi desbloqueado e volta a ser atendido normalmente.")

def channel_peer(c,customer):
    """Melhor canal para falar com o cliente: WhatsApp vinculado, Telegram vinculado ou o número verificado."""
    ids=c.execute('SELECT channel,peer FROM identities WHERE customer_id=? ORDER BY CASE channel WHEN "whatsapp" THEN 0 ELSE 1 END, CASE WHEN peer LIKE "conn:%" THEN 1 ELSE 0 END',(customer['id'],)).fetchall()
    for row in ids:
        if row['channel'] in ('whatsapp','telegram'):return row['channel'],row['peer']
    if customer['phone']:return 'whatsapp',customer['phone']+'@c.us'
    return None,None

def cmd_msg(c,rest,actor):
    raw,text=_phone_arg(rest)
    if not raw or not text:return '⚠️ Use: #msg 62999998888 sua mensagem'
    cu=find_by_phone(c,raw)
    if not cu:return _not_found(raw)
    channel,peer=channel_peer(c,cu)
    if not channel:return f"⚠️ {cu['name']} não tem WhatsApp ou Telegram vinculado."
    text=text[:2000]
    queue(c,channel,peer,text,kind="support")
    ticket=c.execute('SELECT id FROM tickets WHERE channel=? AND peer=? AND status="open" ORDER BY id DESC LIMIT 1',(channel,peer)).fetchone()
    if ticket:c.execute('INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,"outgoing",?,?)',(ticket['id'],text,time.time()))
    audit(c,actor,'master_message',f"{cu['id']}:{channel}")
    return f"📨 Mensagem enviada para {cu['name']} pelo {'WhatsApp' if channel=='whatsapp' else 'Telegram'}."

def cmd_pedidos(c,rest,actor):
    rows=c.execute('SELECT o.id,o.amount,o.status,cu.name FROM orders o LEFT JOIN customers cu ON cu.id=o.customer_id WHERE o.status IN ("review","awaiting_payment") AND coalesce(o.archived,0)=0 ORDER BY CASE o.status WHEN "review" THEN 0 ELSE 1 END,o.id DESC LIMIT 15').fetchall()
    if not rows:return '✅ Nenhum pedido pendente.'
    return '💳 *Pedidos pendentes*\n'+'\n'.join(f"#{r['id']} · {(r['name'] or 'Cliente')[:25]} · {_money(r['amount'])} · {STATUS.get(r['status'],r['status'])}" for r in rows)+'\n\nPara confirmar: #aprovar número · Para cancelar: #recusar número'

def _order_cmd(c,rest,actor,action):
    from .orders import apply_action, OrderError
    m=re.match(r'#?(\d{1,9})\b',rest)
    if not m:return f"⚠️ Informe o número do pedido. Exemplo: #{'aprovar' if action=='paid' else 'recusar'} 15\nEnvie #pedidos para ver a lista."
    try:
        order=apply_action(c,int(m.group(1)),action,actor)
    except OrderError as exc:
        return f'⚠️ Pedido #{m.group(1)} não encontrado.' if exc.status==404 else f'⚠️ Não foi possível: {exc.detail}.'
    if action=='paid':
        return f"✅ Pagamento do pedido #{order['id']} confirmado ({_money(order['amount'])}). O cliente foi avisado. Para entregar o acesso, use Pedidos → Entregar no painel."
    return f"❌ Pedido #{order['id']} cancelado. O cliente foi avisado."

def cmd_resumo(c,rest,actor):
    now=datetime.now(TZ)
    day=now.replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
    month=now.replace(day=1,hour=0,minute=0,second=0,microsecond=0).timestamp()
    def sales(since):
        r=c.execute('SELECT count(*),coalesce(sum(amount),0) FROM orders WHERE status IN ("paid","fulfilled") AND created>=?',(since,)).fetchone()
        return r[0],r[1]
    (dn,dv),(mn,mv)=sales(day),sales(month)
    from .flow import validity
    active=sum(1 for r in c.execute('SELECT expires FROM customers WHERE ever_client=1 AND coalesce(archived,0)=0') if validity(r['expires']))
    trials=c.execute('SELECT count(*) FROM trials WHERE created>=?',(day,)).fetchone()[0]
    tickets=c.execute('SELECT count(*) FROM tickets WHERE status="open"').fetchone()[0]
    pending=c.execute('SELECT count(*) FROM orders WHERE status IN ("review","awaiting_payment")').fetchone()[0]
    return (f"📊 *Resumo · {now.strftime('%d/%m/%Y %H:%M')}*\n"
            f"💰 Vendas hoje: {dn} · {_money(dv)}\n💰 Vendas no mês: {mn} · {_money(mv)}\n"
            f"👥 Clientes ativos: {active}\n🎁 Testes hoje: {trials}\n🛠 Atendimentos abertos: {tickets}\n💳 Pedidos pendentes: {pending}")

CUSTOMER_COMMANDS={'cliente':cmd_cliente,'buscar':cmd_buscar,'vencendo':cmd_vencendo,'vencidos':cmd_vencidos,
                   'bloquear':lambda c,r,a:_block(c,r,a,1),'desbloquear':lambda c,r,a:_block(c,r,a,0),'msg':cmd_msg,
                   'pedidos':cmd_pedidos,'aprovar':lambda c,r,a:_order_cmd(c,r,a,'paid'),'recusar':lambda c,r,a:_order_cmd(c,r,a,'cancelled'),'resumo':cmd_resumo}
