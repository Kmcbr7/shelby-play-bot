import pytest

from app import support_ai, tutorials
from app.db import db


def _add(c, **kw):
    body = {'title': 'Vídeo oficial Shelby', 'url': 'https://www.youtube.com/watch?v=exemplo',
            'category': 'tv', 'topic': 'instalar', 'device': 'Smart TV Samsung',
            'app': 'AppExemplo', 'keywords': 'samsung instalar', 'active': True}
    body.update(kw)
    return tutorials.create_tutorial(c, body)


def test_crud_categorias_e_desativar():
    with db() as c:
        item = _add(c, category='scripts', topic='usar', title='Como usar o script Shelby')
        assert item['category'] == 'scripts' and item['active'] == 1
        item = tutorials.update_tutorial(c, item['id'], {'active': 0, 'category': 'bots_automacoes'})
        assert item['active'] == 0 and item['category'] == 'bots_automacoes'
        assert tutorials.list_tutorials(c, active_only=True) == []
        # categoria/assunto inválidos caem para geral/outro, sem quebrar
        item2 = _add(c, category='inventada', topic='inventado')
        assert item2['category'] == 'geral' and item2['topic'] == 'outro'


def test_url_precisa_ser_https_sem_senha():
    with db() as c:
        for bad in ['http://youtube.com/watch?v=x', 'youtube.com/watch?v=x',
                    'https://user:pass@youtube.com/watch?v=x', '']:
            with pytest.raises(ValueError):
                _add(c, url=bad)


def test_escolha_por_aparelho_app_assunto_e_categoria():
    with db() as c:
        _add(c)
        _add(c, title='Script Shelby passo a passo', category='scripts', topic='usar',
             device='', app='', keywords='script ssh instalar usar',
             url='https://www.youtube.com/watch?v=script')
        _add(c, title='Desativado', active=False, url='https://www.youtube.com/watch?v=off')
        tv = tutorials.pick_tutorial(c, text='como instalar na minha samsung?', topic='instalar')
        assert tv['title'] == 'Vídeo oficial Shelby'
        script = tutorials.pick_tutorial(c, text='como usar o script ssh?', category='scripts')
        assert script['title'] == 'Script Shelby passo a passo'
        assert tutorials.pick_tutorial(c, text='qual o preço do plano premium?') is None


def test_ia_so_cita_link_cadastrado_e_ativo():
    with db() as c:
        c.execute('DELETE FROM tutorials')
        customer = c.execute(
            "INSERT INTO customers(phone,name,ever_client) VALUES('5511','Ana',1)").lastrowid
        cust = c.execute('SELECT * FROM customers WHERE id=?', (customer,)).fetchone()
        k = support_ai.knowledge(c, cust, 'whatsapp')
        assert 'nenhum tutorial cadastrado' in k and 'nunca invente' in k
        _add(c)
        k = support_ai.knowledge(c, cust, 'whatsapp')
        assert 'TUTORIAIS APROVADOS' in k
        assert 'https://www.youtube.com/watch?v=exemplo' in k
        # append garante o link certo uma vez, e não inventa sem casamento
        out = tutorials.append_tutorial(c, 'Vamos instalar juntos.', text='instalar samsung', topic='instalar')
        assert out.count('watch?v=exemplo') == 1
        assert tutorials.append_tutorial(c, out, text='instalar samsung', topic='instalar') == out
        assert tutorials.append_tutorial(c, 'Preço no menu.', text='quanto custa?') == 'Preço no menu.'


def test_tipos_video_texto_e_ambos():
    with db() as c:
        c.execute('DELETE FROM tutorials')
        texto = _add(c, kind='texto', url='', title='Entrar com acesso passo a passo',
                     topic='entrar', content='1) Abra o aplicativo.\n2) Toque em Entrar.\n3) Use os dados recebidos.')
        assert texto['kind'] == 'texto' and texto['url'] == ''
        out = tutorials.append_tutorial(c, 'Vamos entrar juntos.', text='como entrar com acesso samsung', topic='entrar')
        assert 'Passo a passo aprovado' in out and '1) Abra o aplicativo.' in out
        ambos = _add(c, kind='ambos', title='Instalar com vídeo e texto',
                     content='1) Abra a loja.\n2) Instale o aplicativo.\n3) Abra e entre.')
        out = tutorials.append_tutorial(c, 'Vamos instalar.', text='instalar samsung', topic='instalar')
        assert 'Passo a passo aprovado' in out and 'Vídeo tutorial' in out
        with pytest.raises(ValueError):
            _add(c, kind='texto', url='', content='')
        with pytest.raises(ValueError):
            _add(c, kind='ambos', content='')
