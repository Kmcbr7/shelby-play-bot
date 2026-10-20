"""Identificação Master por identidade entregue pelo worker, nunca por texto do contato."""
import re
from .db import setting

def canonical_contacts(value, channel):
    if not isinstance(value,str) or len(value)>1000:
        raise ValueError('Informe os contatos por texto, um por linha')
    items=[]
    for entry in re.split(r'[,;\n]+',value):
        entry=entry.strip()
        if not entry:continue
        if channel=='whatsapp':
            entry=re.sub(r'[+() .-]','',entry)
            valid=re.fullmatch(r'[1-9]\d{9,14}',entry)
        else:
            valid=re.fullmatch(r'[1-9]\d{4,19}',entry)
        if not valid:
            raise ValueError('Use WhatsApp com DDI e DDD ou ID numérico pessoal positivo do Telegram; um por linha')
        if entry not in items:items.append(entry)
    if len(items)>20:raise ValueError('Cadastre até 20 identidades Master por canal')
    return '\n'.join(items)

def raw_peer(peer):
    match=re.fullmatch(r'conn:\d+:(.+)',str(peer))
    return match.group(1) if match else str(peer)

def is_master(c,event):
    if setting(c,'master_enabled')!='true':return False
    if event['channel']=='whatsapp':
        phone=event.get('verified_phone')
        return bool(phone and phone in setting(c,'master_whatsapp_phones').splitlines())
    if event['channel']=='telegram':
        peer=raw_peer(event['peer'])
        return bool(re.fullmatch(r'[1-9]\d{4,19}',peer) and peer in setting(c,'master_telegram_ids').splitlines())
    return False
