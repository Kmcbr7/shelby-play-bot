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
