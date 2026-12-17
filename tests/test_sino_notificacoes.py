from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "app/static/shelby-play/notifications-pro.js").read_text()
CSS = (ROOT / "app/static/shelby-play/notifications-pro.css").read_text()
API = (ROOT / "app/panel_api.py").read_text()
HTML = (ROOT / "app/templates/panel.html").read_text()


def test_sino_abre_lista_propria():
    assert "stopImmediatePropagation" in JS
    assert "sino-panel" in JS and "panel.hidden?open():close()" in JS
    assert "/api/ui/notifications" in JS


def test_tocar_marca_lida_e_navega():
    assert "/api/ui/notifications/read" in JS
    assert "openTicket(item.id)" in JS and "openOrder(item.id)" in JS
    assert "Marcar todas como lidas" in JS


def test_backend_traz_solicitacao_com_cliente_e_resumo():
    assert "Solicitação aguardando você" in API
    assert "LEFT JOIN customers" in API and "'kind':'ticket'" in API
    assert "items.sort" in API


def test_assets_carregam_por_ultimo_e_mobile():
    assert "notifications-pro.css?v=3.4.2" in HTML
    assert "notifications-pro.js?v=3.4.1" in HTML
    assert "@media(max-width:700px)" in CSS and "z-index:201" in CSS


def test_lista_ancorada_topo_direita_sem_cortar():
    assert "box-sizing:border-box" in CSS
    assert "top:88px;right:18px;left:auto" in CSS
    assert "top:84px;bottom:auto;right:12px;left:auto" in CSS
    assert "bottom:92px" not in CSS


def test_painel_nao_e_aside_nem_herda_transform_da_sidebar():
    # panel.css joga todo <aside> para fora da tela no celular
    # (aside{transform:translateX(-100%)}); o sino nao pode ser aside
    # nem ter transform/animacao que o desloque.
    assert "createElement('div')" in JS
    assert "createElement('aside')" not in JS
    assert "transform:none!important" in CSS
    assert "transition:none!important" in CSS
    assert "translateY" not in CSS and "translateX" not in CSS
    assert "width:min(380px,calc(100vw - 24px))" in CSS
    assert "position:fixed;top:88px;right:18px;left:auto" in CSS
