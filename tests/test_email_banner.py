import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from app.email_banner import banner_html, render_email_html
from app.email_marketing import capture_email, send_campaign


def test_banner_clicavel_com_imagem_e_botao():
    out = banner_html('Promoção Shelby', 'https://exemplo.com/oferta',
                      'Quero aproveitar', 'https://shelby.example')
    assert '<a href="https://exemplo.com/oferta"' in out
    assert 'https://shelby.example/static/shelby-play/login-robo.webp' in out
    assert 'Quero aproveitar' in out and 'SHELBY SYSTEMS' in out


def test_banner_sem_link_da_oferta_aponta_para_shelby():
    out = banner_html('Novidade', '', '', 'https://shelby.example/')
    assert '<a href="https://shelby.example/"' in out


def test_envio_automatico_com_banner_botao_e_sair():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    capture_email(c, 'cliente@example.com', 'Maria Silva', consent=True)
    sent = []
    result = send_campaign(
        c, 'Promo', 'Assunto da promo', 'Olá {primeiro_nome}, chegou novidade.',
        lambda *args: sent.append(args), base_url='https://shelby.example',
        headline='Novidade pra você', cta_text='Ver oferta',
        cta_url='https://exemplo.com/oferta', sleep=lambda *_: None, approved=True)
    assert result['sent'] == 1
    html_body = sent[0][3]
    assert 'login-robo.webp' in html_body
    assert html_body.count('https://exemplo.com/oferta') >= 2  # banner + botão
    assert '/email/sair/' in html_body and 'Maria' in html_body


def test_link_invalido_recusado():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    try:
        send_campaign(c, 'Promo', 'Assunto ok', 'Mensagem longa o bastante.',
                      lambda *a: None, cta_url='javascript:alert(1)')
        raise AssertionError('deveria recusar')
    except ValueError as exc:
        assert 'https://' in str(exc)


def test_render_escapa_html():
    out = render_email_html('<script>x</script>', headline='<b>Oi</b>')
    assert '<script>' not in out and '&lt;script&gt;' in out


def test_banner_com_imagem_modelo_do_dono():
    out = banner_html('App TV sem complicação', 'https://exemplo.com/oferta',
                      'Quero aproveitar', 'https://shelby.example',
                      subheadline='Ativação assistida pela Shelby', badge='NOVIDADE',
                      image_url='/email/banner/' + 'a' * 32 + '.png', style='ouro')
    assert 'https://shelby.example/email/banner/' + 'a' * 32 + '.png' in out
    assert 'NOVIDADE' in out and 'Ativação assistida' in out
    assert 'login-robo.webp' not in out  # modelo substitui o robô padrão


def test_sem_aprovacao_nao_dispara():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    capture_email(c, 'cliente@example.com', 'Maria Silva', consent=True)
    try:
        send_campaign(c, 'Promo', 'Assunto da promo', 'Olá, chegou novidade.',
                      lambda *a: None, sleep=lambda *_: None)
        raise AssertionError('deveria exigir aprovação da prévia')
    except ValueError as exc:
        assert 'aprove' in str(exc)
    # Prévia (dry_run) não precisa de aprovação e não envia.
    r = send_campaign(c, 'Promo', 'Assunto da promo', 'Olá, chegou novidade.',
                      lambda *a: None, dry_run=True)
    assert r['would_send'] == 1
