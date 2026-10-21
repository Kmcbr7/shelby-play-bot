import re
from .db import setting, queue, audit

CHANNEL_NAMES={'whatsapp':'WhatsApp','telegram':'Telegram','cliente':'Área do Cliente'}

def notify(c, subject, detail):
    audit(c, 'system', 'notification', subject[:150])
    peer = setting(c, 'admin_telegram_peer')
    if peer and peer.lstrip('-').isdigit():
        queue(c, 'telegram', peer, '🔔 Shelby Play\n'+subject+'\n\n'+detail)

def _route(c, channel, peer):
    """Prefixo de conexão do WhatsApp para os avisos e o número conectado a ela.

    Se o cliente chegou por uma conexão extra de atendimento (conn:N:...), o aviso
    sai pela mesma conexão; caso contrário, pela conexão principal do WhatsApp."""
    match=re.fullmatch(r'conn:(\d+):.+',str(peer)) if channel=='whatsapp' else None
    if match:
        acc=c.execute('SELECT id,identity,status,attendance,enabled FROM service_accounts WHERE id=? AND channel="whatsapp"',(int(match.group(1)),)).fetchone()
        if acc and acc['enabled'] and acc['attendance']:
            return 'conn:'+str(acc['id'])+':',(acc['identity'] if acc['status']=='connected' else '')
    row=c.execute('SELECT identity,status FROM connections WHERE channel="whatsapp"').fetchone()
    return '',(row['identity'] if row and row['status']=='connected' else '')

def whatsapp_team_targets(c, channel='', peer=''):
    """Números que recebem o aviso no WhatsApp: Master + (opcional) o próprio número conectado."""
    prefix,own=_route(c,channel,peer)
    phones=[p.strip() for p in setting(c,'master_whatsapp_phones').splitlines() if re.fullmatch(r'[1-9]\d{9,14}',p.strip())]
    if setting(c,'notify_connected_number','true')=='true' and re.fullmatch(r'[1-9]\d{9,14}',str(own or '')):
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

def handoff(c, channel, peer, customer, category, summary, ai_summary=''):
    # Cancela mensagens automáticas pendentes do cliente antes de enfileirar os avisos da equipe.
    c.execute('UPDATE outbox SET status="cancelled" WHERE channel=? AND peer=? AND status IN ("pending","leased")',(channel,peer))
    current=c.execute('SELECT id FROM tickets WHERE channel=? AND peer=? AND status="open" AND category=?',(channel,peer,category)).fetchone()
    if current:
        ticket_id=current['id']
    else:
        full=summary+(('\n\nO que a IA já tentou:\n'+ai_summary) if ai_summary else '')
        ticket_id=c.execute('INSERT INTO tickets(customer_id,channel,peer,category,summary,created) VALUES(?,?,?,?,?,strftime("%s","now"))',(customer['id'] if customer else None,channel,peer,category,full[:4000])).lastrowid
        name=(customer['name'] if customer else '') or 'Cliente'
        phone=(customer['phone'] or customer['contact_phone'] or '') if customer else ''
        identity=name+' · '+(phone or re.sub(r'^conn:\d+:','',peer))
        notify(c, f'Atendimento humano #{ticket_id}', f'Cliente: {identity}\nCanal: {CHANNEL_NAMES.get(channel,channel)}\nMotivo: {category}\n{summary}'+(f'\n\n🤖 O que a IA já tentou:\n{ai_summary[:1500]}' if ai_summary else '')+f'\n\nAssuma a conversa. O bot está pausado. Ao terminar, clique em Resolver no painel ou envie #resolver {ticket_id} no seu chat Master com o bot.')
        text=(f'🔔 *Shelby Play · Atendimento humano #{ticket_id}*\n\n'
              f'👤 Cliente: {identity}\n'
              f'📡 Canal: {CHANNEL_NAMES.get(channel,channel)}\n'
              f'📌 Motivo: {category}\n'
              f'📝 Resumo: {summary[:1200]}'
              +(f'\n\n🤖 O que a IA já tentou:\n{ai_summary[:1500]}' if ai_summary else '\n\n🤖 A IA não participou deste atendimento.')
              +f'\n\n✅ Ao terminar, envie *#resolver {ticket_id}* aqui no chat com o bot.\n🙋 Para silenciar a IA e assumir: *#assumir {ticket_id}*')
        notify_whatsapp_team(c,text[:3800],channel,peer)
    c.execute('UPDATE conversations SET paused=1 WHERE channel=? AND peer=?',(channel,peer))
    return ticket_id
