import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app import email_campaign_ai as ai  # noqa: E402

BRIEF = {'objective': 'Reativar clientes que sumiram', 'offer': 'App TV com ativação assistida',
         'audience': 'quem já foi cliente', 'tone': 'premium', 'price': '', 'deadline': '',
         'cta_url': 'https://exemplo.com/app-tv'}


def variant(**over):
    base = {'subject': 'Sentimos sua falta por aqui', 'preheader': 'Uma novidade feita para você',
            'headline': 'Volte a assistir sem complicação',
            'body': 'Olá, {primeiro_nome}. Preparamos um caminho simples para você retomar '
                    'seu App TV com ativação assistida pela equipe Shelby, sem dor de cabeça '
                    'e com suporte de verdade quando precisar.',
            'benefits': ['Ativação assistida', 'Suporte profissional', 'Tudo em um só lugar'],
            'cta_text': 'Quero voltar'}
    base.update(over)
    return base


def caller_returning(payload):
    def call(messages):
        call.messages = messages
        return json.dumps(payload, ensure_ascii=False)
    return call


def test_generates_three_editable_variants_without_inventing():
    call = caller_returning({'variants': [variant(), variant(subject='Sua TV merece esse cuidado'),
                                          variant(subject='Um convite especial da Shelby')]})
    result = ai.generate(BRIEF, call)
    assert len(result['variants']) == 3
    v = result['variants'][0]
    assert v['subject'] and v['preheader'] and v['cta_text'] == 'Quero voltar'
    assert 'https://exemplo.com/app-tv' in v['body_text']
    assert 'SHELBY SYSTEMS' in v['preview_html'] and 'Quero voltar' in v['preview_html']
    prompt = call.messages[0]['content'] + call.messages[1]['content']
    assert 'NUNCA invente preço' in prompt and 'NENHUM' in prompt


def test_invented_discount_is_refused():
    call = caller_returning({'variants': [variant(body='Olá, {primeiro_nome}. Aproveite 50% de '
                                                  'desconto hoje no App TV com ativação assistida '
                                                  'e suporte profissional da Shelby para você.')]})
    try:
        ai.generate(BRIEF, call)
        raise AssertionError('deveria recusar desconto inventado')
    except ai.GenerationRefused as exc:
        assert 'não informou' in str(exc)


def test_informed_price_and_deadline_are_allowed():
    brief = dict(BRIEF, price='R$ 29,90 no primeiro mês', deadline='até domingo')
    call = caller_returning({'variants': [variant(
        subject='Volte por R$ 29,90 no primeiro mês',
        body='Olá, {primeiro_nome}. Você pode voltar por R$ 29,90 no primeiro mês, '
             'com ativação assistida e suporte profissional. Vale até domingo, '
             'sem complicação para retomar seu App TV.')]})
    result = ai.generate(brief, call)
    assert 'R$ 29,90' in result['variants'][0]['subject']


def test_invented_link_and_urgency_are_refused():
    for bad in (variant(body='Olá, {primeiro_nome}. Entre em https://site-inventado.com e '
                             'retome seu App TV com ativação assistida e suporte da Shelby.'),
                variant(subject='Últimas vagas para voltar')):
        try:
            ai.generate(BRIEF, caller_returning({'variants': [bad]}))
            raise AssertionError('deveria recusar')
        except ai.GenerationRefused:
            pass


def test_brief_validation_and_bad_json():
    try:
        ai.generate({'objective': '', 'offer': ''}, caller_returning({'variants': []}))
        raise AssertionError('brief vazio deveria falhar')
    except ValueError:
        pass
    try:
        ai.generate(BRIEF, lambda messages: 'não é json')
        raise AssertionError('json inválido deveria falhar')
    except ai.GenerationRefused:
        pass


def test_preview_escapes_html():
    v = ai.parse_variants(json.dumps({'variants': [variant(
        headline='<script>alert(1)</script> Volte já')]}), ai.normalize_brief(BRIEF))[0]
    assert '<script>' not in v['preview_html']


def test_panel_assets_have_ai_generator():
    root = pathlib.Path(__file__).resolve().parents[1]
    js = (root / 'app/static/shelby-play/email-marketing-pro.js').read_text()
    panel = (root / 'app/templates/panel.html').read_text()
    assert 'Criar campanha com IA' in js and 'ai/generate' in js
    assert 'Aprovar esta variação' in js and 'banner' in js and 'aprovação' in js
    assert 'emkt-banner-file' in js and 'banner-model' in js
    assert 'email-marketing-pro.js?v=1.4.1' in panel
    assert 'Gemini separado do atendimento' not in js


def test_banner_do_servico_gerado_pela_ia():
    v = variant(banner={'headline': 'Cinema em casa, sem complicação',
                        'subheadline': 'App TV com ativação assistida',
                        'badge': 'novidade',
                        'visual': 'TV grande com robô Shelby e luz dourada'})
    brief = dict(BRIEF, banner_style='ouro',
                 banner_instruction='TV grande, clima de cinema')
    result = ai.generate(brief, caller_returning({'variants': [v]}))
    banner = result['variants'][0]['banner']
    assert banner['headline'] == 'Cinema em casa, sem complicação'
    assert banner['badge'] == 'NOVIDADE' and banner['style'] == 'ouro'
    preview = result['variants'][0]['preview_html']
    assert 'Cinema em casa' in preview and 'NOVIDADE' in preview


def test_banner_com_modelo_do_dono_na_previa():
    brief = dict(BRIEF, banner_mode='adaptar',
                 banner_image_url='/email/banner/' + 'b' * 32 + '.jpg')
    result = ai.generate(brief, caller_returning({'variants': [variant()]}))
    assert '/email/banner/' + 'b' * 32 + '.jpg' in result['variants'][0]['preview_html']


def test_modelo_sem_imagem_e_recusado():
    brief = dict(BRIEF, banner_mode='modelo', banner_image_url='')
    try:
        ai.generate(brief, caller_returning({'variants': [variant()]}))
        raise AssertionError('deveria pedir a imagem modelo')
    except ValueError as exc:
        assert 'imagem modelo' in str(exc)


def test_marketing_key_ui_and_fallback_warning():
    root = pathlib.Path(__file__).resolve().parents[1]
    js=(root/'app/static/shelby-play/email-marketing-pro.js').read_text()
    backend=(root/'app/email_campaign_ai.py').read_text()
    routes=(root/'app/email_marketing.py').read_text()
    assert 'Chave Gemini só do Marketing' in js and 'Testar chave do Marketing' in js
    assert 'marketing_gemini_key' in backend and 'encrypt(value)' in backend
    assert 'FALLBACK_WARNING' in backend and 'using_fallback' in backend
    assert "/ai/key" in routes and "/ai/key/test" in routes
    assert 'support_ai_key' in backend  # fallback somente quando marketing vazia
