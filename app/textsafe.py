"""v2.5.4 · Higiene de textos: nunca levar corpo bruto de mídia (base64) para resumos,
avisos ou prompts de IA, e montar resumos curtos e legíveis para a equipe."""
import re

MEDIA_LABELS = {'image': '[imagem]', 'imagem': '[imagem]', 'sticker': '[figurinha]', 'figurinha': '[figurinha]',
                'audio': '[áudio]', 'áudio': '[áudio]', 'ptt': '[áudio]', 'video': '[vídeo]', 'vídeo': '[vídeo]',
                'document': '[arquivo]', 'arquivo': '[arquivo]'}
MARKERS = set(MEDIA_LABELS.values())
_B64_RUN = re.compile(r'(?:data:[\w/+.-]+;base64,)?[A-Za-z0-9+/=_-]{120,}')
IGNORED_PEER = re.compile(r'(@newsletter|@broadcast|@g\.us)$', re.I)


def ignored_peer(peer):
    """Canais, listas de transmissão, status e grupos nunca abrem atendimento."""
    raw = re.sub(r'^conn:\d+:', '', str(peer or ''))
    return bool(IGNORED_PEER.search(raw)) or raw == 'status@broadcast'


def media_label(kind):
    return MEDIA_LABELS.get(str(kind or '').casefold(), '[arquivo]')


def _guess(blob):
    b = blob.split('base64,', 1)[-1]
    if blob.startswith('data:image') or b.startswith(('/9j/', 'iVBOR', 'R0lGOD', 'UklGR')):
        return '[imagem]'
    if blob.startswith(('data:audio', 'data:video')) or b.startswith(('T2dnU', 'SUQz', '//uQ', '//s', 'GkXf', 'AAAAGGZ0eX', 'AAAAIGZ0eX', 'AAAAHGZ0eX')):
        return '[áudio]' if not blob.startswith('data:video') else '[vídeo]'
    return '[arquivo]'


def looks_like_media(text):
    t = (text or '').strip()
    if not t:
        return False
    if t.startswith('data:') and ';base64,' in t[:80]:
        return True
    return len(t) >= 120 and not re.search(r'\s', t) and bool(re.fullmatch(r'[A-Za-z0-9+/=_-]+', t))


def clean(text, limit=None):
    """Troca blocos base64/mídia por marcadores legíveis e corta com segurança."""
    t = str(text or '')
    if looks_like_media(t):
        t = _guess(t.strip())
    else:
        t = _B64_RUN.sub(lambda m: _guess(m.group(0)), t)
    return cut(t, limit) if limit else t


def cut(text, limit):
    t = str(text or '')
    if len(t) <= limit:
        return t
    piece = t[:max(1, limit - 1)]
    space = piece.rfind(' ')
    if space > limit * 0.6:
        piece = piece[:space]
    return piece.rstrip(' ,.;:') + '…'


def one_line(text, limit=200):
    return cut(re.sub(r'\s+', ' ', clean(text)).strip(), limit)


def _first_sentence(text, limit):
    t = one_line(text, 600)
    m = re.match(r'(.+?[.!?])(\s|$)', t)
    return cut(m.group(1) if m and len(m.group(1)) >= 25 else t, limit)


def short_summary(history, fallback=''):
    """Resumo de uma ou duas frases: o que o cliente quis e o que a IA tentou."""
    history = history or []
    users = [h.get('content', '') for h in history if h.get('role') == 'user' and clean(h.get('content', '')).strip() not in MARKERS]
    bots = [h.get('content', '') for h in history if h.get('role') == 'assistant']
    wanted = users[0] if users else fallback
    parts = []
    if wanted:
        parts.append('O cliente pediu ajuda com: “' + one_line(wanted, 160) + '”.')
    if bots:
        parts.append(f'A IA respondeu {len(bots)} vez(es); última orientação: ' + _first_sentence(bots[-1], 160).rstrip('.') + '.')
    elif wanted:
        parts.append('A IA ainda não tinha orientado.')
    return ' '.join(parts) or 'Sem descrição do cliente até o momento.'


def readable_phone(phone):
    """5562933334444 → +55 (62) 93333-4444."""
    d = re.sub(r'\D', '', str(phone or ''))
    if d.startswith('55') and len(d) in (12, 13):
        local = d[4:]
        return f'+55 ({d[2:4]}) {local[:-4]}-{local[-4:]}'
    return ('+' + d) if d else ''
