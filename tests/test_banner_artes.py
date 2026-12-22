import base64, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
STATIC=ROOT/"app/static/shelby-play"
def test_artes_embutidas_sem_rota_estatica():
    js=(STATIC/"banner-pro-v4.js").read_text(encoding="utf-8")
    uris=re.findall(r"art:\s*'(data:image/webp;base64,[^']+)'",js)
    assert len(uris)==6
    assert len(set(uris))==6  # seis artes diferentes
    for u in uris:
        raw=base64.b64decode(u.split(",",1)[1])
        assert raw[:4]==b"RIFF" and raw[8:12]==b"WEBP" and len(raw)>20_000
    assert "/static/shelby-play/banner-" not in js  # sem rota/extensao/cache
    assert "slides.map" in js and "data-bp-art" in js and "this.remove()" not in js
def test_css_e_panel_v4():
    css=(STATIC/"banner-pro-v4.css").read_text(encoding="utf-8")
    assert "img.bp-art.on{opacity:1!important}" in css
    panel=(ROOT/"app/templates/panel.html").read_text(encoding="utf-8")
    assert "banner-pro-v4.css?v=4.2.1" in panel
    assert "banner-pro-v4.js?v=4.2.0" in panel
    assert "banner-pro.js?v=3" not in panel

def test_banners_robo_nunca_seguidos():
    js=(STATIC/"banner-pro-v4.js").read_text(encoding="utf-8")
    kinds=re.findall(r"(?:kind:\s*'(robo)',[^\n]*\n\s*)?kicker:",js)
    assert len(kinds)==6 and kinds.count("robo")==3
    for a,b in zip(kinds,kinds[1:]+kinds[:1]):
        assert not (a=="robo" and b=="robo")  # nem no ciclo, voltando ao primeiro
    assert "ROBÔ DE ATENDIMENTO" in js
    assert "ROBÔ ANTI-LINK · GRUPOS" in js
    kickers=re.findall(r"kicker: '([^']+)'",js)
    assert kickers==["BEM-VINDO AO SHELBY SYSTEMS","ROBÔ DE ATENDIMENTO","MARKETING SHELBY","ROBÔ ANTI-LINK · GRUPOS","VENDAS · PIX","ASSISTENTE IA"]
