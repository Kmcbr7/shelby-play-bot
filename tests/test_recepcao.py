import json
import time

from app import studio
from app.db import db, init_db
from app.flow import PITCH

NEW = '🚀 Produtos, serviços e automações com IA em um só lugar — atendimento rápido, marketing e suporte profissional.'
OLD_TEXT = ('{emoji_saudacao} {saudacao}, {nome}!\n'
            '🤖 Sou o Shelby, assistente virtual da Shelby Systems.\n'
            '📺 Canais ao vivo, filmes, séries e esportes em um só lugar — na sua TV, celular ou computador.\n\n'
            '{aviso_master}Como posso ajudar?')


def test_recepcao_sem_canais():
    assert PITCH == NEW
    assert NEW in studio.STEPS['welcome']['text']
    assert 'Canais ao vivo' not in studio.STEPS['welcome']['text']


def test_migracao_atualiza_padrao_antigo_e_preserva_personalizado():
    custom = 'Boas-vindas personalizadas do dono.'
    with db() as c:
        c.execute("INSERT INTO bot_studio_versions(status,config,created) VALUES('published',?,?)",
                  (json.dumps({'steps': {'welcome': {'todos': {'text': OLD_TEXT, 'buttons': {}},
                                                     'telegram': {'text': custom, 'buttons': {}}}}}), time.time()))
    init_db()
    with db() as c:
        config = studio.published(c)['config']
    assert NEW in config['steps']['welcome']['todos']['text']
    assert 'Canais ao vivo' not in config['steps']['welcome']['todos']['text']
    assert config['steps']['welcome']['telegram']['text'] == custom


def test_migracao_variantes_preserva_personalizado_e_master():
    variants = {
        'todos': 'Olá {nome}!\nCanais ao vivo, filmes, séries e esportes em um só lugar - na sua TV, celular ou computador\n\n{aviso_master}Texto do dono.',
        'telegram': 'Oi!\n📺  canais   ao vivo , filmes , series e esportes em um so lugar — na sua TV, celular ou computador.  \n{aviso_master}Como posso ajudar?',
        'whatsapp': 'Bem-vindo!\nCanais ao vivo, filmes, séries e esportes em um só lugar.\n{aviso_master}Fale comigo.',
    }
    with db() as c:
        c.execute("INSERT INTO bot_studio_versions(status,config,created) VALUES('published',?,?)",
                  (json.dumps({'steps': {'welcome': {k: {'text': v, 'buttons': {}} for k, v in variants.items()}}}), time.time()))
    init_db()
    with db() as c:
        config = studio.published(c)['config']
    for scope in variants:
        text = config['steps']['welcome'][scope]['text']
        assert NEW in text
        assert 'anais ao vivo' not in text
        assert '{aviso_master}' in text
    assert 'Texto do dono.' in config['steps']['welcome']['todos']['text']


def test_apply_troca_frase_antiga_e_mantem_linha_master():
    text = ('{emoji_saudacao} {saudacao}, {nome}!\n'
            '📺 Canais ao vivo, filmes, séries e esportes em um só lugar — na sua TV, celular ou computador.\n\n'
            '{aviso_master}Como posso ajudar?')
    config = {'steps': {'welcome': {'todos': {'text': text, 'buttons': {}}}}}
    token = studio._preview.set(config)
    try:
        with db() as c:
            message, _ = studio.apply(c, 'welcome', 'fallback', [], {'name': 'Ana', 'channel': 'telegram', 'master': True})
    finally:
        studio._preview.reset(token)
    assert NEW in message
    assert 'Canais ao vivo' not in message
    assert '👑 Seu contato tem acesso Master.' in message
