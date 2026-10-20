"""Apresentação comercial do catálogo; IDs e segredos do fornecedor permanecem iguais."""
from .trial_catalog import TRIAL_CATALOG, LEGACY_TRIAL_CATALOG
from .db import setting

# Não presumir duração, classificação de conteúdo ou compatibilidade não declarada.
CLIENT_TRIALS = {
    'iptv_p2p': ('📺 TV + P2P · 3 horas', '3 horas'),
    'adult': ('🔞 Completo com adultos · 18+', 'Conforme os dados de acesso enviados'),
    'family': ('👨‍👩‍👧 Completo sem adultos', 'Conforme os dados de acesso enviados'),
    'xc': ('📲 Modelo XC', 'Conforme os dados de acesso enviados'),
    'smarters': ('📲 Smarters', 'Conforme os dados de acesso enviados'),
    'dual': ('📺 2 telas + PixelP2 · 3h', '3 horas'),
    'partners': ('🤝 Aplicativos parceiros', 'Conforme os dados de acesso enviados'),
    'p2power': ('🔥 P2Power', 'Conforme os dados de acesso enviados'),
    'pixelp2': ('🔥 PixelP2 · 3 horas', '3 horas'),
    'music': ('🎵 Power Music · 12 horas', '12 horas'),
}

def available_trials(c,include_disabled=False):
    if not include_disabled and setting(c, 'trials_enabled') != 'true':
        return []
    return [t['id'] for t in TRIAL_CATALOG + LEGACY_TRIAL_CATALOG
            if setting(c, 'trial_url_' + t['id'])]

def device_trials(device):
    # Celular: escolha comercial expressamente definida pelo proprietário.
    if device == 'mobile':
        return ['p2power', 'pixelp2', 'iptv_p2p']
    return list(CLIENT_TRIALS)

PLATFORMS = {
    'mobile': [('Android', '📱 Android'), ('iOS', '🍎 iPhone / iPad')],
    'box': [('Android TV', '📦 Android TV / Google TV'), ('Fire TV', '🔥 Fire TV Stick'), ('Outro sistema', '📦 Outro sistema')],
    'computer': [('Windows', '💻 Windows'), ('macOS', '🍎 macOS'), ('Linux', '💻 Linux')],
}

def app_matches(app, device, brand='', platform=''):
    """Uma lista vazia continua sendo genérica; restrições explícitas não são ignoradas."""
    tags = [v.strip().casefold() for v in app['brands'].split(',') if v.strip()]
    if not tags:
        return True
    aliases = {platform.casefold()}
    if device == 'tv':
        aliases = {brand.casefold()}
    if platform in ('Android TV', 'Fire TV'):
        aliases.add('android')
    if platform == 'iOS':
        aliases.update(['iphone', 'ipad'])
    return bool(aliases.intersection(tags))
