from app.flow import greeting_parts
from app import studio


def test_greeting_emoji_by_time_of_day():
    assert greeting_parts(8) == ('☀️', 'Bom dia')
    assert greeting_parts(14) == ('🌤️', 'Boa tarde')
    assert greeting_parts(20) == ('🌙', 'Boa noite')
    assert greeting_parts(3) == ('🌙', 'Boa noite')


def test_studio_default_welcome_uses_time_emoji():
    assert studio.STEPS['welcome']['text'].startswith('{emoji_saudacao} {saudacao}')
    assert 'emoji_saudacao' in studio.VARIABLES
    assert '👋' not in studio.STEPS['welcome']['text']


def test_whatsapp_menu_has_no_brand_header():
    js = open('workers/whatsapp/index.js', encoding='utf-8').read()
    assert "title:'Shelby Systems'" not in js
