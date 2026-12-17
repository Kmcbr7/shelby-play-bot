from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_magic_removido_do_painel_fluxo_e_ia():
    for rel in ['app/static/shelby-play/panel.js','app/flow.py','app/support_ai.py','app/main.py','app/db.py']:
        assert 'magic' not in (ROOT/rel).read_text().lower(), rel
def test_area_ia_limpa_com_interruptor_e_status():
    panel=(ROOT/'app/static/shelby-play/panel.js').read_text()
    for marker in ['ai-switch','ai-status','support_ai_provider','support_ai_key','Create API key']:
        assert marker in panel
