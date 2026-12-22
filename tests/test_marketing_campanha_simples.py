"""Nova campanha: contatos e grupos escolhidos na mesma tela, sem marcação automática."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "app/static/shelby-play/marketing-simple-pro.js").read_text()
CSS = (ROOT / "app/static/shelby-play/marketing-simple-pro.css").read_text()
PANEL = (ROOT / "app/templates/panel.html").read_text()


def test_destino_logo_apos_canal():
    assert "channelLabel.after(dest)" in JS
    for value in ("people", "groups", "both"):
        assert f"data-mk-target" in JS and f"'{value}'" in JS
    # Sem name: salvar o rascunho não mistura o destino no payload.
    assert 'name="target"' not in JS


def test_destino_vira_padrao_no_agendamento():
    assert "campaignSchedule" in JS
    assert "const target=store.get(id)" in JS
    assert "f.elements.target.value=target" in JS
    assert "dispatchEvent(new Event('change'))" in JS


def test_grupos_aparecem_na_mesma_tela():
    assert "contactPicker.after(picker)" in JS
    assert "mk-group-picker" in JS and ".mk-group-picker" in CSS
    assert "Escolha os " in JS
    assert "Marque só os que você quer. Os desmarcados não recebem." in JS
    assert "if(v==='people'){loadToken++;picker.hidden=true;}else loadPicker();" in JS
    assert "if(v==='groups'){contactLoadToken++;contactPicker.hidden=true;}else loadContactPicker();" in JS


def test_busca_contador_e_limpar_selecao():
    assert "data-mk-group-search" in JS
    assert "Buscar pelo nome" in JS
    assert "data-mk-group-counter" in JS
    assert "selecionado(s)" in JS
    assert "data-mk-group-clear" in JS
    assert "normalize(item.textContent)" in JS


def test_nada_marcado_sozinho_em_campanha_nova():
    assert "let selected=new Set(id&&saved?.channel===currentChannel" in JS
    assert "nada é marcado sozinho" in JS
    # Sem botão de selecionar todos: marcação é manual, grupo a grupo.
    assert "Selecionar todos" not in JS


def test_so_autorizados_e_disponiveis_podem_ser_marcados():
    assert "g.available&&g.authorized" in JS
    assert "sem autorização do admin" in JS
    assert "indisponível nesta conexão" in JS
    assert "input type=\"checkbox\" disabled data-mk-group" in JS


def test_conexao_e_grupos_marcados_vao_para_agendamento():
    assert "store.setSelection(id" in JS
    assert "selection?.accountId" in JS
    assert "selection?.groups?.length" in JS
    assert "wanted.has(Number(box.value))" in JS
    assert "box.checked=on" in JS


def test_etiquetas_recolhidas_e_agrupadas():
    assert "document.createElement('details')" in JS
    for group in ("Situação do cliente", "Interesses", "Não quer ofertas"):
        assert group in JS
    assert "data-seg-campaign-tag" in JS  # mesmos inputs, filtro intacto


def test_grupos_esconde_publico_e_etiquetas():
    assert "audienceLabel.hidden=onlyGroups" in JS
    assert "[hidden]{display:none!important}" in CSS


def test_menos_rolagem_e_acoes_fixas():
    assert "ta.rows=5" in JS
    assert "mk-actions" in JS and "position:sticky" in CSS
    assert "mk-sample-fold" in JS


def test_assets_carregados_por_ultimo():
    assert "marketing-simple-pro.css?v=1.8.0" in PANEL
    assert "marketing-simple-pro.js?v=1.8.0" in PANEL
    assert PANEL.index("marketing-simple-pro.js") > PANEL.index("segmentation-pro.js")
    assert PANEL.index("marketing-simple-pro.js") > PANEL.index("email-marketing-pro.js")


def test_contatos_autorizados_na_mesma_tela():
    assert "dest.after(contactPicker)" in JS
    assert "mk-contact-picker" in JS and ".mk-contact-picker" in CSS
    assert "Escolha os contatos" in JS
    assert "Só quem autorizou promoções neste canal" in JS
    assert "/api/ui/marketing/contacts?account_id=" in JS
    assert "contact.authorized" in JS


def test_contatos_busca_contador_limpar_e_reativacao():
    for marker in ("data-mk-contact-search", "data-mk-contact-counter",
                   "data-mk-contact-clear", "data-mk-contact-filter"):
        assert marker in JS
    for label in ("Sem conversa há 30+ dias", "90+ dias · reativação", "180+ dias"):
        assert label in JS
    assert "days>=contactFilterDays" in JS
    assert "sem conversa há" in JS


def test_contatos_nada_marcado_sozinho_e_sem_selecionar_todos():
    assert "let selectedContacts=new Set(id&&savedPeople?.channel===currentChannel" in JS
    assert "nada é marcado sozinho" in JS
    assert "Selecionar todos" not in JS


def test_contatos_marcados_vao_para_publico_e_agendamento():
    assert "store.setPeopleSelection(id" in JS
    assert "campaigns\\/(\\d+)\\/(schedule|audience)" in JS
    assert "body={...body,contacts:selection?.contacts||[]}" in JS


def test_intervalos_anti_ban_configuraveis_em_minutos():
    assert "Ritmo anti-ban (minutos)" in JS
    assert 'name="mk_people_minutes" min="3"' in JS
    assert 'name="mk_group_minutes" min="10"' in JS
    assert 'name="mk_pause_every"' in JS and 'name="mk_pause_minutes" min="10"' in JS
    assert "people_interval_minutes" in JS and "group_interval_minutes" in JS
    assert "mínimo de 3 min entre contatos" in JS
    assert "mínimo de 10 min entre" in JS
    assert ".mk-pace" in CSS


def test_duas_conexoes_rotuladas_e_modo_moderado():
    assert "Marketing exclusivo" in JS
    assert "Atendimento + Marketing · modo moderado" in JS
    assert "proteger o número principal" in JS
    assert "mk-conn-card" in JS and ".mk-conn-card" in CSS
    assert "data-mk-contact-account" in JS and "data-mk-group-account" in JS


def test_toque_entra_na_configuracao():
    # Telegram/E-mail/Grupos/Ambos rolam até a área certa e focam o título,
    # em vez de trocar fora da vista no celular.
    assert "const revealConfig=el=>" in JS
    assert "scroller.scrollTo({top:Math.max(0,top),behavior:'smooth'})" in JS
    assert "heading.focus({preventScroll:true})" in JS
    assert "apply(b.dataset.mkTarget,true)" in JS
    assert "revealConfig(emailBox)" in JS
    assert "revealOnChannelChange=true" in JS
    assert ".mk-config-flash" in CSS
    assert "scroll-margin-bottom:92px" in CSS


def test_etiquetas_nao_congelam_botoes():
    # Regressão: paint() reescrevia o summary dentro do MutationObserver,
    # gerando mutação infinita e congelando canal/destino em produção
    # assim que as etiquetas carregavam.
    assert "if(summary.innerHTML!==html)summary.innerHTML=html" in JS
    assert "if(grouping)return;grouping=true;" in JS
