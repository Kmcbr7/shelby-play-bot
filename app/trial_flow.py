"""Apresentação comercial do catálogo; IDs e segredos do fornecedor permanecem iguais."""
from .trial_catalog import TRIAL_CATALOG, LEGACY_TRIAL_CATALOG
from .db import setting

# Não presumir duração, classificação de conteúdo ou compatibilidade não declarada.
CLIENT_TRIALS = {
    'adult': ('TESTE COMPLETO C/ ADULTOS 🔞 · SHELBY TV', 'Conforme os dados de acesso enviados'),
    'family': ('TESTE COMPLETO S/ ADULTOS · SHELBY TV', 'Conforme os dados de acesso enviados'),
    'p2p_adult': ('P2P | TESTE COMPLETO C/ ADULTOS 🔞 · SHELBY TV', 'Conforme os dados de acesso enviados'),
    'p2p_family': ('P2P | TESTE COMPLETO S/ ADULTOS · SHELBY TV', 'Conforme os dados de acesso enviados'),
}

def available_trials(c,include_disabled=False):
    if not include_disabled and setting(c, 'trials_enabled') != 'true':
        return []
    # Só as 4 modalidades Shelby TV aprovadas; as anteriores ficam
    # preservadas no painel, fora da tela do cliente e da validação Master.
    return [kind for kind in CLIENT_TRIALS
            if setting(c, 'trial_url_' + kind)]

def device_trials(device):
    # Mesmas 4 opções Shelby TV em qualquer dispositivo.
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
