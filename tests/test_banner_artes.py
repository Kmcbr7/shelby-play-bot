import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "app/static/shelby-play"
ARTES = ["banner-atendimento-v2.jpg", "banner-marketing-v2.jpg",
         "banner-pix-v2.jpg", "banner-ia-v2.jpg"]

def test_quatro_artes_empilhadas_uma_por_slide():
    js = (STATIC / "banner-pro.js").read_text(encoding="utf-8")
    for arte in ARTES:
        assert (STATIC / arte).stat().st_size > 50_000
        assert js.count(arte) == 1, arte
    arts = re.findall(r"art:\s*'/static/shelby-play/(banner-[a-z]+-v2\.jpg)", js)
    assert arts == ARTES
    # uma <img> por slide, sem trocar src do mesmo elemento (causa do sumiço)
    assert "slides.map" in js and "data-bp-art" in js
    assert "art.src = slide.art" not in js
    assert "onload=" not in js and "onerror=" not in js
    assert "this.remove()" not in js

def test_css_so_arte_ativa_visivel():
    css = (STATIC / "banner-pro.css").read_text(encoding="utf-8")
    assert "img.bp-art" in css and "object-fit:cover" in css
    assert "img.bp-art.on{opacity:1!important}" in css

def test_panel_carrega_banner_3_1_0():
    panel = (ROOT / "app/templates/panel.html").read_text(encoding="utf-8")
    assert "banner-pro.css?v=3.1.0" in panel
    assert "banner-pro.js?v=3.1.0" in panel
