from .db import setting, queue, audit

def notify(c, subject, detail):
    audit(c, 'system', 'notification', subject[:150])
    peer = setting(c, 'admin_telegram_peer')
    if peer and peer.lstrip('-').isdigit():
        queue(c, 'telegram', peer, '🔔 Shelby Play\n'+subject+'\n\n'+detail)

def handoff(c, channel, peer, customer, category, summary):
    current=c.execute('SELECT id FROM tickets WHERE channel=? AND peer=? AND status="open" AND category=?',(channel,peer,category)).fetchone()
    if current:
        ticket_id=current['id']
    else:
        ticket_id=c.execute('INSERT INTO tickets(customer_id,channel,peer,category,summary,created) VALUES(?,?,?,?,?,strftime("%s","now"))',(customer['id'] if customer else None,channel,peer,category,summary[:4000])).lastrowid
        identity=(customer['name']+' · '+(customer['phone'] or peer)) if customer else peer
        notify(c, f'Atendimento humano #{ticket_id}', f'Cliente: {identity}\nCanal: {channel}\nMotivo: {category}\n{summary}\nAssuma a conversa. O bot está pausado. Ao terminar, clique em Resolver no painel ou envie #resolver {ticket_id} no seu chat Master com o bot.')
    c.execute('UPDATE outbox SET status="cancelled" WHERE channel=? AND peer=? AND status IN ("pending","leased")',(channel,peer))
    c.execute('UPDATE conversations SET paused=1 WHERE channel=? AND peer=?',(channel,peer))
    return ticket_id
