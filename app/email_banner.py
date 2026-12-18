"""Banner premium clicável dos e-mails Shelby.

Três origens, sempre com prévia e aprovação do dono antes do disparo:
1. IA cria o banner do serviço desejado (título, subtítulo, selo, estilo
   e descrição visual) e o sistema renderiza em HTML de e-mail.
2. Dono envia uma imagem modelo: ela entra no banner como está, com
   título e botão por baixo (clientes de e-mail não lidam bem com texto
   sobre imagem, então nada importante fica só dentro da imagem).
3. Sem modelo: robô Shelby no layout premium padrão.

Layout em tabela + estilos inline (o que clientes de e-mail entendem).
O banner inteiro é um link. Sem link de oferta informado, aponta para a
página inicial da Shelby (base_url); nunca inventa destino comercial.
"""
import html
import re

ROBOT_PATH = '/static/shelby-play/login-robo.webp?v=6.3.0'

# Estilos que a IA pode escolher para o banner do serviço.
BANNER_STYLES = {
    'shelby': 'linear-gradient(135deg,#07142e,#0d2a5c 60%,#123a7a)',
    'ouro': 'linear-gradient(135deg,#1a1405,#4a3608 60%,#8a6414)',
    'verde': 'linear-gradient(135deg,#04140d,#0a3524 60%,#0f5c3a)',
    'roxo': 'linear-gradient(135deg,#140826,#33135c 60%,#53248a)',
    'vermelho': 'linear-gradient(135deg,#1c0606,#571212 60%,#8a1f1f)',
}


def _safe_url(url, base_url=''):
    url = str(url or '').strip()
    if re.match(r'https?://', url):
        return url
    base = str(base_url or '').rstrip('/')
    return (base + '/') if base else ''


def _safe_image_url(url, base_url=''):
    """Imagem do banner: https absoluta ou caminho servido pela Shelby."""
    url = str(url or '').strip()
    if re.match(r'https?://', url):
        return url
    if url.startswith('/email/banner/') or url.startswith('/static/'):
        base = str(base_url or '').rstrip('/')
        return (base + url) if base else url
    return ''


def banner_html(headline, cta_url='', cta_text='', base_url='',
                subheadline='', badge='', image_url='', style='shelby'):
    esc = html.escape
    base = str(base_url or '').rstrip('/')
    target = _safe_url(cta_url, base_url)
    gradient = BANNER_STYLES.get(style, BANNER_STYLES['shelby'])
    button = ''
    if cta_text:
        button = ('<span style="display:inline-block;margin-top:14px;background:'
                  'linear-gradient(135deg,#f0d27a,#c49a2e);color:#141414;'
                  'font:700 14px Arial,sans-serif;padding:11px 22px;'
                  f'border-radius:999px;white-space:nowrap">{esc(cta_text)} &rarr;</span>')
    badge_html = ''
    if badge:
        badge_html = ('<span style="display:inline-block;background:rgba(212,175,55,.18);'
                      'border:1px solid rgba(212,175,55,.7);color:#f0d27a;'
                      'font:700 11px Arial,sans-serif;letter-spacing:2px;'
                      f'padding:5px 12px;border-radius:999px">{esc(badge)}</span>')
    sub_html = ''
    if subheadline:
        sub_html = (f'<div style="color:#c9d8f5;font:15px/1.5 Arial,sans-serif;'
                    f'margin-top:8px">{esc(subheadline)}</div>')
    model = _safe_image_url(image_url, base_url)
    if model:
        # Imagem modelo do dono em largura total + título/botão embaixo,
        # legível mesmo se o cliente de e-mail bloquear imagens.
        inner = (
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="border-collapse:collapse;background:{gradient};'
            'border:1px solid rgba(212,175,55,.55);border-radius:18px;overflow:hidden">'
            f'<tr><td><img src="{esc(model, quote=True)}" width="600" '
            f'alt="{esc(headline or "Shelby Systems", quote=True)}" '
            'style="display:block;width:100%;max-width:600px;height:auto;border:0"></td></tr>'
            '<tr><td style="padding:22px 26px 26px">'
            '<div style="color:#d4af37;font:700 11px Arial,sans-serif;letter-spacing:3px">'
            'SHELBY SYSTEMS</div>'
            + (f'<div style="margin-top:10px">{badge_html}</div>' if badge_html else '')
            + f'<div style="color:#ffffff;font:700 25px/1.22 Arial,sans-serif;margin-top:10px">'
            f'{esc(headline or "Novidades Shelby Systems")}</div>'
            + sub_html + button +
            '</td></tr></table>')
    else:
        img = (base + ROBOT_PATH) if base else ROBOT_PATH
        inner = (
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="border-collapse:collapse;background:{gradient};'
            'border:1px solid rgba(212,175,55,.55);border-radius:18px;overflow:hidden">'
            '<tr>'
            '<td style="padding:26px 8px 26px 26px;vertical-align:middle">'
            '<div style="color:#d4af37;font:700 11px Arial,sans-serif;letter-spacing:3px">'
            'SHELBY SYSTEMS</div>'
            + (f'<div style="margin-top:10px">{badge_html}</div>' if badge_html else '')
            + f'<div style="color:#ffffff;font:700 25px/1.22 Arial,sans-serif;margin-top:10px">'
            f'{esc(headline or "Novidades Shelby Systems")}</div>'
            + sub_html + button + '</td>'
            '<td width="150" style="padding:10px 14px 10px 0;vertical-align:middle;text-align:right">'
            f'<img src="{esc(img, quote=True)}" width="140" alt="Robô Shelby Systems" '
            'style="display:block;width:140px;max-width:100%;height:auto;border:0"></td>'
            '</tr></table>')
    if target:
        return (f'<a href="{esc(target, quote=True)}" target="_blank" '
                f'style="display:block;text-decoration:none">{inner}</a>')
    return inner


def render_email_html(body, headline='', cta_text='', cta_url='', base_url='',
                      footer_html='', banner=True, banner_subheadline='',
                      banner_badge='', banner_image_url='', banner_style='shelby'):
    """HTML final do envio: banner clicável no topo, corpo, botão e rodapé SAIR."""
    esc = html.escape
    blocks = []
    for chunk in re.split(r'\n\s*\n', str(body or '').strip()):
        lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
        if not lines:
            continue
        if all(ln.startswith(('•', '-', '*')) for ln in lines):
            items = ''.join(
                f'<li style="margin:6px 0;color:#33415e">'
                f'{esc(re.sub(r"^[•\-*]\s*", "", ln))}</li>' for ln in lines)
            blocks.append(f'<ul style="padding-left:20px;margin:0 0 16px">{items}</ul>')
        else:
            blocks.append(
                '<p style="color:#33415e;font:16px/1.65 Arial,sans-serif;margin:0 0 16px">'
                + '<br>'.join(esc(ln) for ln in lines) + '</p>')
    target = _safe_url(cta_url, base_url)
    button = ''
    if cta_text and target:
        button = ('<p style="margin:22px 0 6px;text-align:center">'
                  f'<a href="{esc(target, quote=True)}" target="_blank" '
                  'style="display:inline-block;background:linear-gradient(135deg,#f0d27a,#c49a2e);'
                  'color:#141414;font:700 15px Arial,sans-serif;text-decoration:none;'
                  f'padding:14px 30px;border-radius:999px;white-space:nowrap">{esc(cta_text)} &rarr;</a></p>')
    top = banner_html(headline, cta_url, cta_text, base_url,
                      subheadline=banner_subheadline, badge=banner_badge,
                      image_url=banner_image_url, style=banner_style) if banner else ''
    return (
        '<div style="background:#eef2fb;padding:22px 12px">'
        '<div style="max-width:600px;margin:0 auto;background:#ffffff;border-radius:20px;'
        'overflow:hidden;font-family:Arial,sans-serif">'
        + top +
        '<div style="padding:26px 28px 10px">' + ''.join(blocks) + button + '</div>'
        '<div style="padding:0 28px 24px">' + footer_html + '</div>'
        '</div></div>')
