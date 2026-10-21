"""v2.5.3 · Encerramento de atendimento humano e comandos internos da equipe.

Os comandos começam com # e só são aceitos de contatos Master verificados
(número do WhatsApp entregue pelo worker ou ID pessoal do Telegram).
Eles são enviados na conversa privada do Master com o bot, então o cliente
nunca vê o comando. O texto digitado por clientes nunca concede acesso.
"""
import re
import time
from .db import setting, queue, audit

DEFAULT_RESOLVED_MESSAGE=(
    '✅ *Atendimento finalizado*\n\n'
    'Olá, {nome}! Sua solicitação foi concluída pela nossa equipe.\n'
    'Obrigado por escolher a Shelby Play. Foi um prazer atender você! 💙\n\n'
    'Se precisar de algo mais, é só enviar *menu* que o Shelby, nosso assistente virtual, está pronto para ajudar.'
)

COMMAND_HELP=(
    '🛠 *Comandos da equipe*\n'
    '#abertos · lista os atendimentos abertos\n'
    '#resolver 12 · encerra o atendimento #12, envia a mensagem de encerramento e devolve a conversa ao bot\n'
    '#resolver 12 sem aviso · encerra sem enviar mensagem ao cliente\n'
    '#assumir 12 · você assume o atendimento #12 e a IA fica em silêncio nessa conversa\n'
    '#retomar 12 · devolve a conversa ao bot sem encerrar\n'
    '#comandos · mostra esta ajuda\n\n'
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
        queue(c,ticket['channel'],ticket['peer'],text)
        c.execute('INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,"outgoing",?,?)',(ticket['id'],text,time.time()))
        sent=True
    audit(c,actor,'ticket_close',ticket['id'])
    return sent

def assume_ticket(c,ticket,actor):
    """A equipe assumiu: silencia a IA neste chamado e mantém o bot pausado."""
    c.execute('UPDATE tickets SET assumed=1 WHERE id=?',(ticket['id'],))
    c.execute('UPDATE conversations SET paused=1 WHERE channel=? AND peer=?',(ticket['channel'],ticket['peer']))
    audit(c,actor,'ticket_assume',ticket['id'])

def is_command(text):
    return bool(re.match(r'^\s*#(resolver|resolvido|abertos|retomar|assumir|comandos|ajuda)\b',text or '',re.I))

def run_command(c,text,actor):
    """Executa um comando da equipe e devolve a resposta para o próprio Master."""
    m=re.match(r'^\s*#(\w+)\s*(.*)$',text.strip(),re.S)
    cmd,rest=m.group(1).casefold(),m.group(2).strip()
    if cmd in ('comandos','ajuda'):
        return COMMAND_HELP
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
