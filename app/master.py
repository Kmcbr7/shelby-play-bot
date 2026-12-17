"""Identificação Master por identidade entregue pelo worker, nunca por texto do contato."""
import re
import unicodedata
from .db import setting

_INVISIBLE = dict.fromkeys(map(ord, '\u200b\u200c\u200d\ufeff'), None)

def _clean(value):
    return unicodedata.normalize('NFKC', value).translate(_INVISIBLE)

def canonical_contacts(value, channel):
    label = 'WhatsApp' if channel == 'whatsapp' else 'Telegram'
    if not isinstance(value, str) or len(value) > 1000:
        raise ValueError(f'{label}: informe os contatos por texto, um por linha')
    items = []
    for number, entry in enumerate(re.split(r'[,;\r\n]+', _clean(value)), 1):
        entry = entry.strip()
        if not entry:
            continue
        if channel == 'whatsapp':
            normalized = re.sub(r'[\s().\-/]', '', entry.removeprefix('+'))
            valid = bool(re.fullmatch(r'[1-9]\d{9,14}', normalized))
            if valid and normalized.startswith('55'):
                valid = len(normalized) in (12, 13)
            hint = 'use DDI + DDD + número, com ou sem +, espaços e pontuação, um por linha'
        else:
            normalized = re.sub(r'[\s().]', '', entry.removeprefix('+'))
            valid = bool(re.fullmatch(r'[1-9]\d{4,19}', normalized))
            hint = 'use somente o ID numérico pessoal positivo, sem @ e sem sinal de menos, um por linha'
        if not valid:
            raise ValueError(f'{label}, linha {number}: {hint}')
        if normalized not in items:
            items.append(normalized)
    if len(items) > 20:
        raise ValueError(f'{label}: cadastre até 20 identidades Master')
    return '\n'.join(items)

def raw_peer(peer):
    match = re.fullmatch(r'conn:\d+:(.+)', str(peer))
    return match.group(1) if match else str(peer)

def is_master(c, event):
    if setting(c, 'master_enabled') != 'true':
        return False
    if event['channel'] == 'whatsapp':
        phone = event.get('verified_phone')
        return bool(phone and phone in setting(c, 'master_whatsapp_phones').splitlines())
    if event['channel'] == 'telegram':
        peer = raw_peer(event['peer'])
        return bool(re.fullmatch(r'[1-9]\d{4,19}', peer) and peer in setting(c, 'master_telegram_ids').splitlines())
    return False
