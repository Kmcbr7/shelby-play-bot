import re
import time
from .db import setting, queue, audit
from .textsafe import clean, cut, short_summary, readable_phone
from .config import BASE_URL

CHANNEL_NAMES={'whatsapp':'WhatsApp','telegram':'Telegram','cliente':'Área do Cliente'}

def telegram_master_targets(c):
    """IDs Telegram do dono: contatos Master do perfil + alerta antigo, sem repetir."""
    ids=[p.strip() for p in setting(c,'master_telegram_ids').splitlines() if re.fullmatch(r'[1-9]\d{4,19}',p.strip())]
    peer=setting(c,'admin_telegram_peer').strip()
    if peer and peer.lstrip('-').isdigit() and peer not in ids:
        ids.append(peer)
    return ids

def notify(c, subject, detail):
    audit(c, 'system', 'notification', subject[:150])
    text='🔔 Shelby Systems\n'+subject+'\n\n'+detail
    # Telegram do dono sempre que houver ID, mesmo com WhatsApp desconectado.
    for peer in telegram_master_targets(c):
        queue(c, 'telegram', peer, text.replace('*',''))
    notify_whatsapp_team(c, text)

def _route(c, channel, peer):
    """Prefixo de conexão do WhatsApp para os avisos e o número conectado a ela.

    Se o cliente chegou por uma conexão extra de atendimento (conn:N:...), o aviso
    sai pela mesma conexão; caso contrário, pela conexão principal do WhatsApp."""
    match=re.fullmatch(r'conn:(\d+):.+',str(peer)) if channel=='whatsapp' else None
    if match:
        acc=c.execute('SELECT id,identity,status,attendance,enabled FROM service_accounts WHERE id=? AND channel="whatsapp"',(int(match.group(1)),)).fetchone()
        if acc and acc['enabled'] and acc['attendance']:
            return 'conn:'+str(acc['id'])+':',(acc['identity'] if acc['status']=='connected' else ''),acc['status']=='connected'
    row=c.execute('SELECT identity,status FROM connections WHERE channel="whatsapp"').fetchone()
    return '',(row['identity'] if row and row['status']=='connected' else ''),bool(row and row['status']=='connected')

def whatsapp_team_targets(c, channel='', peer=''):
    """Números que recebem o aviso no WhatsApp: Master + (opcional) o próprio número conectado."""
    prefix,own,connected=_route(c,channel,peer)
    # WhatsApp desconectado não descarta o aviso: ele fica na fila (outbox)
    # para os números Master e sai quando a conexão voltar.
    phones=[p.strip() for p in setting(c,'master_whatsapp_phones').splitlines() if re.fullmatch(r'[1-9]\d{9,14}',p.strip())]
    if connected and setting(c,'notify_connected_number','true')=='true' and re.fullmatch(r'[1-9]\d{9,14}',str(own or '')):
        phones.append(own)
    unique=[]
    for p in phones:
        if p not in unique:unique.append(p)
    return [prefix+p+'@c.us' for p in unique]

def notify_whatsapp_team(c, text, channel='', peer=''):
    targets=whatsapp_team_targets(c,channel,peer)
    for target in targets:
        queue(c,'whatsapp',target,text)
    if targets:
        audit(c,'system','notification_whatsapp',str(len(targets))+' destino(s)')
    return targets

def _ticket_identity(c, ticket):
    customer=c.execute('SELECT * FROM customers WHERE id=?',(ticket['customer_id'],)).fetchone() if ticket['customer_id'] else None
    name=re.sub(r'\s+',' ',(customer['name'] if customer else '') or 'Cliente').strip()[:60]
    phone=(customer['phone'] or customer['contact_phone'] or '') if customer else ''
    if not phone:
        raw=re.sub(r'^conn:\d+:','',str(ticket['peer']))
        phone=raw.split('@')[0] if raw.endswith('@c.us') else ''
    return name, (readable_phone(phone) or 'número não informado pelo canal')

def notice_text(c, ticket, update=False):
    """Aviso da equipe: curto, legível e sem corpo bruto de mídia (v2.5.4)."""
    name,phone=_ticket_identity(c,ticket)
    tid=ticket['id']
    offline=bool(ticket['offline'])
    title=f'🔔 *Shelby Systems · {"Novo recado no atendimento" if update else "Atendimento humano"} #{tid}*'
    lines=[title]
    if offline:
        lines.append('🌙 *Fora do horário* — a equipe estava offline; o cliente deixou recado.')
    lines+=['',f'👤 Cliente: {name} · {phone}',f'📡 Canal: {CHANNEL_NAMES.get(ticket["channel"],ticket["channel"])}',f'📌 Motivo: {cut(ticket["category"] or "Atendimento",80)}',
            f'❓ Dúvida: {cut(ticket["brief"] or "Sem descrição do cliente até o momento.",420)}',
            f'📝 Resumo: {cut(ticket["brief"] or ticket["summary"] or "Sem descrição.",420)}']
    if ticket['recado']:
        lines.append(f'✉️ Recado: {cut(clean(ticket["recado"]),600)}')
    elif offline:
        lines.append('✉️ Recado: o cliente ainda não deixou recado.')
    lines+=['','⏸️ O bot está pausado nesta conversa até o atendimento ser resolvido.',f'🔗 Painel: {BASE_URL}/',f'✅ *#resolver {tid}* · encerra e avisa o cliente',f'🙋 *#assumir {tid}* · silencia a IA e você assume']
    return '\n'.join(lines)[:3800]

def notify_ticket(c, ticket_id, update=False):
    """Envia o aviso do chamado ao Telegram do admin e aos WhatsApp da equipe."""
    ticket=c.execute('SELECT * FROM tickets WHERE id=?',(ticket_id,)).fetchone()
    if not ticket:return
    text=notice_text(c,ticket,update)
    audit(c,'system','notification',f'Atendimento humano #{ticket_id}')
    for peer in telegram_master_targets(c):
        queue(c,'telegram',peer,text.replace('*',''))
    notify_whatsapp_team(c,text,ticket['channel'],ticket['peer'])
    c.execute('UPDATE tickets SET notified=?,notice_pending=0 WHERE id=?',(time.time(),ticket_id))

def handoff(c, channel, peer, customer, category, summary, ai_summary='', history=None, offline=None):
    """Abre (ou reaproveita) o chamado humano.

    Dentro do horário, a equipe é avisada na hora. Fora do horário (v2.5.4), o chamado
    fica aberto com offline=1 e o aviso sai junto com o recado do cliente (ou depois
    de alguns minutos, se ele não deixar recado)."""
    from .hours import is_open
    if offline is None:
        offline=not is_open(c)
    # Cancela mensagens automáticas pendentes do cliente antes de enfileirar os avisos da equipe.
    c.execute('UPDATE outbox SET status="cancelled" WHERE channel=? AND peer=? AND status IN ("pending","leased")',(channel,peer))
    current=c.execute('SELECT id FROM tickets WHERE channel=? AND peer=? AND status="open" AND category=?',(channel,peer,category)).fetchone()
    if current:
        ticket_id=current['id']
    else:
        summary=clean(summary)
        ai_summary=clean(ai_summary)
        full=summary+(('\n\nO que a IA já tentou:\n'+ai_summary) if ai_summary else '')
        brief=short_summary(history or [],fallback=re.sub(r'^.*?Última mensagem:\s*','',summary,flags=re.S) if 'Última mensagem:' in summary else summary.split('\n')[-1])
        ticket_id=c.execute('INSERT INTO tickets(customer_id,channel,peer,category,summary,created,offline,brief,notice_pending) VALUES(?,?,?,?,?,strftime("%s","now"),?,?,?)',(customer['id'] if customer else None,channel,peer,category,full[:4000],int(bool(offline)),brief[:600],int(bool(offline)))).lastrowid
        if not offline:
            notify_ticket(c,ticket_id)
    c.execute('UPDATE conversations SET paused=1 WHERE channel=? AND peer=?',(channel,peer))
    return ticket_id

RECADO_NOTICE_INTERVAL=3600

def add_recado(c, ticket, text):
    """Anexa o recado ao chamado. Primeiro recado: avisa a equipe. Depois: no máximo um aviso por hora.

    Retorna True quando este foi o primeiro recado do chamado."""
    piece=cut(clean(text),1500)
    first=not ticket['recado']
    recado=((ticket['recado']+'\n') if ticket['recado'] else '')+piece
    c.execute('UPDATE tickets SET recado=?,summary=? WHERE id=?',(recado[-3000:],(ticket['summary']+'\nRecado: '+piece)[:4000],ticket['id']))
    if first or ticket['notice_pending']:
        notify_ticket(c,ticket['id'])
    elif time.time()-float(ticket['notified'] or 0)>=RECADO_NOTICE_INTERVAL:
        notify_ticket(c,ticket['id'],update=True)
    return first

def flush_pending(c, older_than=600):
    """Chamados fora do horário sem recado: avisa a equipe depois de alguns minutos para nada se perder."""
    rows=c.execute('SELECT id FROM tickets WHERE status="open" AND notice_pending=1 AND created<?',(time.time()-older_than,)).fetchall()
    for row in rows:
        notify_ticket(c,row['id'])
    return len(rows)
