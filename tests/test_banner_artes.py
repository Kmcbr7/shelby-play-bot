import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app/static/shelby-play"
ARTES = ["banner-atendimento.webp", "banner-marketing.webp",
         "banner-pix.webp", "banner-ia.webp"]


def test_cada_banner_tem_arte_propria_sem_robo_repetido():
    js = (STATIC / "banner-pro.js").read_text(encoding="utf-8")
    for arte in ARTES:
        assert (STATIC / arte).stat().st_size > 50_000
        assert js.count(arte) == 1, arte
    assert "login-robo" not in js
    assert "bp-art" in js
    arts = re.findall(r"art:\s*'/static/shelby-play/(banner-[a-z]+\.webp)", js)
    assert arts == ARTES
    assert "this.remove()" not in js


def test_css_arte_cobre_banner_com_gradiente_legivel():
    css = (STATIC / "banner-pro.css").read_text(encoding="utf-8")
    assert "img.bp-art" in css
    assert "object-fit:cover" in css
    assert "linear-gradient(90deg" in css
    assert ".shelby-hero.banner-pro>img.bp-art," in css


def test_panel_carrega_banner_3_0_1():
    panel = (ROOT / "app/templates/panel.html").read_text(encoding="utf-8")
    assert "banner-pro.css?v=3.0.1" in panel
    assert "banner-pro.js?v=3.0.1" in panel
