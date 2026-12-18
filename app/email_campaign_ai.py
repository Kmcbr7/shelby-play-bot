"""IA geradora de campanha de e-mail marketing Shelby.

Usa o provedor já configurado no painel (Gemini gratuito por padrão, via
support_ai: mesma chave/modelo, nenhuma credencial nova). Gera 3 variações
editáveis (assunto, prévia, título, corpo e botão) a partir do objetivo e
da oferta que o dono informar.

Regra de ouro, travada em código (não só no prompt): a IA NÃO pode inventar
preço, desconto, prazo, quantidade nem link. Todo número/%/valor em R$ e toda
URL da resposta precisam existir literalmente no que o dono informou; se
aparecer algo novo, a geração é recusada com aviso em português e nada é
preenchido na tela. Após o dono aprovar uma variação, o envio é automático com banner
Shelby clicável e botão (anti-spam do email_marketing continua valendo).
"""
import html
import json
import re

MAX_FIELD = 600
TONES = {'premium': 'premium e elegante', 'direto': 'direto e objetivo',
         'amigavel': 'amigável e próximo', 'urgente': 'de oportunidade, sem exagero'}
BANNER_STYLES = {'shelby', 'ouro', 'verde', 'roxo', 'vermelho'}
BANNER_MODES = {'ia', 'modelo', 'adaptar'}  # IA cria / usa imagem do dono / adapta sobre ela

_NUMBER_RE = re.compile(r'\d+(?:[.,]\d+)?\s*%?')
_MONEY_RE = re.compile(r'R\$\s*\d+(?:[.,]\d+)?')
_URL_RE = re.compile(r'https?://[^\s<>"\')]+|www\.[^\s<>"\')]+')
_URGENCY_RE = re.compile(
    r'\b(últimas?\s+(vagas|unidades|horas)|só\s+hoje|termina\s+hoje|'
    r'corre\s+que\s+acaba|estoque\s+limitado|por\s+tempo\s+limitado)\b', re.I)


class GenerationRefused(ValueError):
    """Resposta da IA recusada (inventou dado ou veio fora do formato)."""


def _clean(value, limit=MAX_FIELD):
    return re.sub(r'\s+', ' ', str(value or '')).strip()[:limit]


def normalize_brief(brief):
    brief = brief or {}
    out = {
        'objective': _clean(brief.get('objective')),
        'offer': _clean(brief.get('offer')),
        'audience': _clean(brief.get('audience'), 200),
        'tone': brief.get('tone') if brief.get('tone') in TONES else 'premium',
        # Só entram se o dono informar; vazio = IA proibida de citar.
        'price': _clean(brief.get('price'), 120),
        'deadline': _clean(brief.get('deadline'), 120),
        'cta_url': _clean(brief.get('cta_url'), 300),
        # Banner do serviço: estilo, instrução visual e origem da imagem.
        'banner_style': brief.get('banner_style') if brief.get('banner_style') in BANNER_STYLES else 'shelby',
        'banner_instruction': _clean(brief.get('banner_instruction'), 300),
        'banner_mode': brief.get('banner_mode') if brief.get('banner_mode') in BANNER_MODES else 'ia',
        'banner_image_url': _clean(brief.get('banner_image_url'), 300),
    }
    if len(out['objective']) < 5 or len(out['offer']) < 3:
        raise ValueError('Conte o objetivo e a oferta para a IA criar a campanha.')
    if out['cta_url'] and not re.match(r'https?://', out['cta_url']):
        raise ValueError('O link do botão precisa começar com https://')
    if out['banner_image_url'] and not (
            re.match(r'https?://', out['banner_image_url'])
            or out['banner_image_url'].startswith('/email/banner/')):
        raise ValueError('Imagem modelo inválida: envie a imagem pelo botão do painel.')
    if out['banner_mode'] in ('modelo', 'adaptar') and not out['banner_image_url']:
        raise ValueError('Envie a imagem modelo do banner ou escolha o banner criado pela IA.')
    return out


def build_messages(brief):
    facts = [f"Objetivo: {brief['objective']}", f"Oferta/produto: {brief['offer']}"]
    if brief['audience']:
        facts.append(f"Público: {brief['audience']}")
    facts.append('Preço/desconto informado pelo dono: ' +
                 (brief['price'] or 'NENHUM — proibido citar preço, desconto, % ou valor'))
    facts.append('Prazo informado pelo dono: ' +
                 (brief['deadline'] or 'NENHUM — proibido criar urgência, prazo ou escassez'))
    facts.append('Link do botão informado pelo dono: ' +
                 (brief['cta_url'] or 'NENHUM — proibido inventar link'))
    facts.append('Banner do serviço: estilo ' + brief['banner_style'] +
                 ('; instrução visual do dono: ' + brief['banner_instruction']
                  if brief['banner_instruction'] else '') +
                 ('; o dono enviou uma imagem modelo e o banner será montado sobre ela'
                  if brief['banner_mode'] in ('modelo', 'adaptar')
                  else '; crie o conceito visual do banner para este serviço'))
    system = (
        'Você é copywriter sênior de e-mail marketing da Shelby Systems (produtos digitais, '
        'automações com IA, atendimento e marketing profissional). Escreva em português do '
        'Brasil, tom ' + TONES[brief['tone']] + ', limpo e premium, sem exagero, sem caixa '
        'alta gritante, sem promessa milagrosa e sem cara de spam. Personalize a saudação '
        'com {primeiro_nome} uma vez no corpo. NUNCA invente preço, desconto, percentual, '
        'prazo, quantidade, garantia, depoimento ou link: use somente os fatos informados. '
        'Cada variação inclui o BANNER do serviço desejado: título curto e forte, '
        'subtítulo de uma linha, selo curto (ex.: NOVIDADE, PREMIUM) e descrição visual '
        'do banner para o dono aprovar na prévia. '
        'Responda SOMENTE com JSON válido, sem markdown, neste formato: '
        '{"variants":[{"subject":"...","preheader":"...","headline":"...",'
        '"body":"parágrafo 1\\n\\nparágrafo 2","benefits":["...","...","..."],'
        '"cta_text":"...","banner":{"headline":"...","subheadline":"...",'
        '"badge":"...","visual":"descrição visual do banner"}}]} com exatamente 3 '
        'variações diferentes de ângulo '
        '(benefício, curiosidade e prova de valor), assunto até 60 caracteres, '
        'preheader até 90, corpo de 60 a 110 palavras, título do banner até 48 caracteres.')
    return [{'role': 'system', 'content': system},
            {'role': 'user', 'content': '\n'.join(facts)}]


def _allowed_numbers(brief):
    allowed = set()
    for value in brief.values():
        for token in _NUMBER_RE.findall(str(value)):
            allowed.add(token.replace(' ', '').rstrip('%').replace(',', '.'))
    return allowed


def _check_no_invention(text, brief):
    allowed = _allowed_numbers(brief)
    # Só barra número com cara de preço/desconto (R$, %, decimal ou "Nx"):
    # inteiro comum ("em 1 clique") não é invenção comercial.
    tokens = _MONEY_RE.findall(text) + re.findall(r'\d+(?:[.,]\d+)?\s*%', text) + \
        re.findall(r'\d+[.,]\d{2}\b', text) + re.findall(r'\d+\s*x\b', text, re.I)
    for token in tokens:
        number = re.sub(r'[^0-9.,]', '', token).replace(',', '.')
        if number not in allowed:
            raise GenerationRefused(
                'A IA tentou citar um número/preço que você não informou '
                f'({token.strip()}). Nada foi preenchido: informe o valor no campo '
                'de preço/desconto ou gere de novo.')
    for url in _URL_RE.findall(text):
        if not brief['cta_url'] or url.rstrip('.,') not in brief['cta_url']:
            raise GenerationRefused(
                'A IA tentou inventar um link. Nada foi preenchido: informe o link '
                'do botão ou gere de novo.')
    if not brief['deadline'] and _URGENCY_RE.search(text):
        raise GenerationRefused(
            'A IA tentou criar urgência sem prazo informado. Nada foi preenchido: '
            'informe o prazo ou gere de novo.')


def parse_variants(raw, brief):
    text = str(raw or '').strip()
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text)
    try:
        data = json.loads(text)
        items = data['variants']
    except Exception:
        raise GenerationRefused('A IA respondeu fora do formato. Toque em gerar de novo.')
    if not isinstance(items, list) or not items:
        raise GenerationRefused('A IA não trouxe variações. Toque em gerar de novo.')
    variants = []
    for item in items[:3]:
        if not isinstance(item, dict):
            continue
        variant = {
            'subject': _clean(item.get('subject'), 90),
            'preheader': _clean(item.get('preheader'), 120),
            'headline': _clean(item.get('headline'), 120),
            'body': str(item.get('body') or '').strip()[:2500],
            'benefits': [_clean(b, 120) for b in (item.get('benefits') or [])[:4]
                         if _clean(b, 120)],
            'cta_text': _clean(item.get('cta_text'), 40) or 'Quero saber mais',
            'cta_url': brief['cta_url'],
            'banner': _parse_banner(item.get('banner'), brief),
        }
        if len(variant['subject']) < 3 or len(variant['body']) < 40:
            continue
        joined = ' '.join([variant['subject'], variant['preheader'], variant['headline'],
                           variant['body'], ' '.join(variant['benefits']),
                           variant['cta_text'], variant['banner']['headline'],
                           variant['banner']['subheadline'], variant['banner']['badge']])
        _check_no_invention(joined, brief)
        variant['body_text'] = _body_text(variant)
        variant['body_email'] = variant['body'] + (
            '\n\n' + '\n'.join('• ' + b for b in variant['benefits'])
            if variant['benefits'] else '')
        variant['preview_html'] = preview_html(variant)
        variants.append(variant)
    if not variants:
        raise GenerationRefused('A IA trouxe variações incompletas. Toque em gerar de novo.')
    return variants


def _parse_banner(raw, brief):
    raw = raw if isinstance(raw, dict) else {}
    return {
        'headline': _clean(raw.get('headline'), 70),
        'subheadline': _clean(raw.get('subheadline'), 120),
        'badge': _clean(raw.get('badge'), 24).upper(),
        'visual': _clean(raw.get('visual'), 300),
        'style': brief['banner_style'],
        'mode': brief['banner_mode'],
        'image_url': brief['banner_image_url'],
    }


def _body_text(variant):
    parts = [variant['headline'], variant['body']]
    if variant['benefits']:
        parts.append('\n'.join('• ' + b for b in variant['benefits']))
    cta = variant['cta_text'] + (f": {variant['cta_url']}" if variant['cta_url'] else '')
    parts.append(cta)
    return '\n\n'.join(p for p in parts if p)


def preview_html(variant, banner_image_url=''):
    """Prévia igual ao envio, para o dono aprovar antes do disparo:
    banner do serviço (IA ou imagem modelo) clicável + corpo + botão."""
    try:
        from .email_banner import render_email_html
    except ImportError:  # teste isolado sem pacote
        from email_banner import render_email_html
    body = variant['body']
    if variant['benefits']:
        body += '\n\n' + '\n'.join('• ' + b for b in variant['benefits'])
    banner = variant.get('banner') or {}
    return render_email_html(
        body, headline=banner.get('headline') or variant['headline'],
        cta_text=variant['cta_text'], cta_url=variant['cta_url'],
        banner_subheadline=banner.get('subheadline', ''),
        banner_badge=banner.get('badge', ''),
        banner_image_url=banner_image_url or banner.get('image_url', ''),
        banner_style=banner.get('style', 'shelby'),
        footer_html='<p style="color:#7f8db3;font-size:11px">Você recebe porque autorizou '
                    'novidades por e-mail. Link SAIR vai no rodapé do envio.</p>')

def generate(brief, caller):
    """caller(messages) -> texto do modelo (em produção: Gemini configurado)."""
    brief = normalize_brief(brief)
    return {'brief': brief, 'variants': parse_variants(caller(build_messages(brief)), brief)}


MARKETING_KEY_SETTING='marketing_gemini_key'
FALLBACK_WARNING='⚠️ Chave Gemini do Marketing vazia: usando temporariamente a chave do atendimento. Cole a chave separada do Marketing para não sobrecarregar a IA que atende.'

def marketing_key_status(c):
    from .db import setting
    configured=bool(setting(c,MARKETING_KEY_SETTING))
    return {'configured':configured,'using_fallback':not configured,'warning':'' if configured else FALLBACK_WARNING}

def save_marketing_key(c, value):
    from .security import encrypt
    value=(value or '').strip()
    if len(value)<20 or len(value)>300 or any(ch.isspace() for ch in value):
        raise ValueError('Cole uma chave Gemini válida do projeto Shelby-Marketing.')
    c.execute('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT)')
    c.execute('INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)',(MARKETING_KEY_SETTING,encrypt(value)))
    return marketing_key_status(c)

def gemini_caller(c):
    """Caller Marketing: chave Gemini separada; fallback atendimento só se vazia, com aviso."""
    from . import support_ai
    from .db import setting
    from .security import decrypt
    import httpx

    marketing_encrypted=setting(c,MARKETING_KEY_SETTING)
    using_fallback=not bool(marketing_encrypted)
    st = support_ai.status(c)
    if using_fallback and not st['enabled']:
        raise ValueError('⚠️ Cole a chave Gemini separada do Marketing no painel ou configure a IA do atendimento.')

    def call(messages):
        prov = 'gemini' if not using_fallback else support_ai.provider(c)
        cfg = support_ai.PROVIDERS[prov]
        model = support_ai.PROVIDERS['gemini']['model'] if not using_fallback else support_ai.model_for(c, prov)
        body = {'model': model, 'messages': messages,
                cfg['tokens_field']: 2500, 'temperature': 0.7}
        if prov == 'gemini':
            body['reasoning_effort'] = 'medium'
        with httpx.Client(timeout=45) as client:
            r = client.post(cfg['url'],
                            headers={'Authorization': 'Bearer ' +
                                     decrypt(marketing_encrypted or setting(c, 'support_ai_key')),
                                     'Content-Type': 'application/json'},
                            json=body)
            r.raise_for_status()
            return r.json()['choices'][0]['message']['content']
    call.provider_label = 'Google Gemini do Marketing (chave separada)' if not using_fallback else st['provider_label']
    call.model = support_ai.PROVIDERS['gemini']['model'] if not using_fallback else st['model']
    call.warning = FALLBACK_WARNING if using_fallback else ''
    call.using_fallback = using_fallback
    return call


def test_marketing_key(c, caller_factory=None):
    caller=(caller_factory(c) if caller_factory else gemini_caller(c))
    try:
        caller([{'role':'user','content':'Responda apenas: OK'}])
    except Exception:
        return {'ok':False,'configured':marketing_key_status(c)['configured'],
                'using_fallback':getattr(caller,'using_fallback',False),
                'warning':getattr(caller,'warning',''),
                'message':'❌ Não consegui validar a chave do Marketing. Confira se copiou a chave do projeto Shelby-Marketing e tente de novo.'}
    return {'ok':True,'configured':marketing_key_status(c)['configured'],
            'using_fallback':getattr(caller,'using_fallback',False),
            'warning':getattr(caller,'warning',''),
            'message':('✅ Chave Gemini do Marketing funcionando, separada do atendimento.' if not getattr(caller,'using_fallback',False) else '✅ IA funcionando no fallback. '+FALLBACK_WARNING)}
