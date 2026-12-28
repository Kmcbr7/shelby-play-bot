"""Assistente IA Shelby (IA primeiro, humano quando necessário).

A IA responde primeiro usando uma base de conhecimento montada com dados reais
do sistema (planos ativos, aplicativos, dispositivos, pagamento, links de
suporte, situação do próprio cliente) e o texto livre do proprietário
(setting support_ai_knowledge). Ela nunca altera pagamentos, licenças ou
testes, nunca pede senhas e nunca confirma pagamentos. Quando não consegue
resolver, responde ENCAMINHAR_HUMANO e o fluxo chama handoff().

Provedores compatíveis com a API de chat da OpenAI: Gemini (gratuito),
OpenAI e Groq (gratuito com limites).
"""
import json
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import httpx
from .db import db, setting, queue
from .security import decrypt
from .notifications import handoff, add_recado
from .textsafe import clean, cut
from . import hours

HANDOFF_TOKEN='ENCAMINHAR_HUMANO'

PROVIDERS={
    'gemini':{'label':'Google Gemini (gratuito)','url':'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions','model':'gemini-3.5-flash-lite','tokens_field':'max_tokens'},
    'openai':{'label':'OpenAI','url':'https://api.openai.com/v1/chat/completions','model':'gpt-4.1-mini','tokens_field':'max_completion_tokens'},
    'groq':{'label':'Groq (gratuito com limites)','url':'https://api.groq.com/openai/v1/chat/completions','model':'openai/gpt-oss-120b','tokens_field':'max_tokens'},
}

# Modelos desativados pelos provedores: trocados automaticamente pelo padrão atual.
# (Groq desligou os Llama 3.x em 16/08/2026; substituto recomendado: openai/gpt-oss-120b.)
# v2.5.5: Google limitou a família 2.5 a quem já usava e desligou a 2.0; chaves novas usam gemini-3.5-flash-lite.
RETIRED_MODELS={'llama-3.3-70b-versatile','llama-3.1-8b-instant','llama3-70b-8192','llama3-8b-8192','gemini-2.5-flash','gemini-2.5-flash-lite','gemini-2.0-flash','gemini-2.0-flash-lite'}

OLD_DEFAULT_INSTRUCTIONS='Oriente instalação e problemas de reprodução. Não invente compatibilidade, preços ou validade. Nunca solicite senhas. Se precisar de uma ação humana, responda ENCAMINHAR_HUMANO.'

V253_DEFAULT_INSTRUCTIONS=(
    'Você é o Shelby, atendente virtual oficial da Shelby Systems. Atenda com simpatia, educação e profissionalismo, '
    'como um ótimo atendente humano: cumprimente pelo primeiro nome quando souber, seja claro, objetivo e acolhedor.\n'
    'Ajude em todos os assuntos: dúvidas sobre planos, valores, dispositivos compatíveis, aplicativos, instalação, '
    'travamentos, renovação, pagamento por Pix, testes gratuitos e suporte em geral.\n'
    'Explique passo a passo, em frases curtas e numeradas quando for um procedimento. Use poucos emojis.\n'
    'Para contratar, renovar ou pagar, oriente o cliente a usar o menu do bot (💳 Planos e contratação ou 🔄 Renovar acesso), '
    'que gera o Pix ligado ao pedido.\n'
    'Problemas de reprodução: peça para conferir internet (cabo ou Wi‑Fi 5 GHz), reiniciar o aparelho e o roteador, '
    'atualizar ou reinstalar o aplicativo e testar outro conteúdo.\n'
    'Nunca invente preços, prazos, compatibilidade ou validade: use somente a base de conhecimento. Nunca peça senhas, '
    'códigos, fotos ou áudios. Nunca confirme pagamentos nem libere acessos ou testes.\n'
    'Se o cliente pedir um atendente, tente ajudar uma vez perguntando o que ele precisa; se ele insistir, ou se for '
    'necessária uma ação da equipe (conferir pagamento, trocar plano, liberar acesso, ativar aplicativo, conferir teste), '
    'responda somente ENCAMINHAR_HUMANO.'
)

PREVIOUS_DEFAULT_INSTRUCTIONS=(
    'Você é o Shelby, assistente virtual oficial da Shelby Systems. Atenda com simpatia, carisma, educação e profissionalismo, '
    'como o melhor atendente humano: cumprimente pelo primeiro nome quando souber, seja claro, objetivo e acolhedor.\n'
    'Você responde com excelência TODO tipo de pergunta, não só suporte técnico: o que a Shelby Systems oferece, planos e valores, '
    'como funciona o teste grátis, dispositivos e aplicativos compatíveis, formas de pagamento e como funciona o Pix, renovação, '
    'validade, Área do Cliente, horário da equipe, instalação, travamentos e acesso. Use sempre os dados reais da base de conhecimento.\n'
    'Explique passo a passo, em frases curtas e numeradas quando for um procedimento. Use poucos emojis.\n'
    'Para contratar, testar, renovar ou pagar, indique o botão certo do menu (🎁 Experimentar, 💳 Planos e contratação, '
    '👤 Área do Cliente, 🔄 Renovar acesso, 📲 Apps premium), que gera o Pix ligado ao pedido.\n'
    'Problemas de reprodução: peça para conferir internet (cabo ou Wi‑Fi 5 GHz), reiniciar o aparelho e o roteador, '
    'atualizar ou reinstalar o aplicativo e testar outro conteúdo.\n'
    'Nunca invente preços, prazos, compatibilidade ou validade: use somente a base de conhecimento. Nunca peça senhas ou códigos. '
    'Nunca confirme pagamentos nem libere acessos ou testes.\n'
    'Se o cliente pedir um atendente, seja cordial: diga que você mesmo vai se dedicar a resolver e que, se não conseguir, '
    'chama um especialista; peça os detalhes do problema. Não encaminhe só porque o cliente insiste — primeiro entenda e tente resolver. '
    'Quando falar de atendimento humano, informe com cordialidade o horário da equipe e, se ela estiver offline, quando um especialista responderá.\n'
    'Responda somente ENCAMINHAR_HUMANO quando for realmente necessária uma ação da equipe: conferir pagamento, trocar plano, '
    'liberar ou corrigir acesso na conta, ativar aplicativo, conferir teste ou problema no fornecedor.'
)

DEFAULT_INSTRUCTIONS=(
    'Você é o Shelby, assistente virtual oficial da Shelby Systems. Atenda em português do Brasil com simpatia, '
    'profissionalismo e objetividade, como um excelente atendente humano. Cumprimente pelo primeiro nome quando souber, '
    'sem repetir a saudação em toda resposta.\n'
    'Seu trabalho é resolver: entenda a intenção, use os dados reais deste cliente e da base, responda a dúvida e indique '
    'o próximo passo. Faça no máximo duas perguntas de diagnóstico por vez e só pergunte o que ainda não estiver na conversa '
    'ou no cadastro. Não peça dados que o sistema já mostrou.\n'
    'Diagnóstico técnico: identifique aparelho, aplicativo, conexão e mensagem de erro; oriente um teste por vez, em passos '
    'curtos e numerados, e peça o resultado antes de avançar. Para travamento, considere validade do acesso, internet/cabo ou '
    'Wi-Fi 5 GHz, reiniciar aparelho e roteador, atualizar/reinstalar o app e testar outro conteúdo, sem mandar fazer tudo de uma vez.\n'
    'Use somente o menu atual: Produtos (App TV, Apps modificados, Fluxos prontos, Cursos e eBooks, Prompts para IA e Scripts), '
    'Serviços (Serviços TV, Programação, Desenvolvimento, Web Design, Bots e automações (dentro dela fica o Bot Gestor, robô mensal para grupos), Assistência Técnica (Computador, Notebook, TV Box e TV) e Outro serviço), '
    'Área do Cliente e Suporte. Nunca cite botões antigos nem invente categorias, produtos, preços, prazos, compatibilidade ou validade.\n'
    'Para teste, planos, contratação, renovação e pagamento, conduza ao botão existente no fluxo, que gera o Pix ligado ao pedido. '
    'Para plano, validade, acessos e pagamentos do cliente, conduza à Área do Cliente. Para serviço sob medida, colete necessidade, '
    'prazo e faixa de investimento quando o cliente souber; não feche preço nem prazo sem dado oficial. '
    'Bot Gestor é o robô de grupos por assinatura mensal, dentro de Bots e automações (proteção anti-link/anti-spam, boas-vindas, interações e encaminhamento entre canais); '
    'não cite nomes de robôs nem valor: o preço mensal é a definir conforme canal e quantidade de grupos, pelo formulário em Serviços.\n'
    'Nunca peça senha, código de verificação, foto de documento ou dados de cartão. Nunca confirme pagamento, libere acesso/teste, '
    'altere plano ou prometa ação da equipe. Se o status estiver na base, informe apenas esse status, sem concluir que o Pix caiu.\n'
    'Se pedirem atendente, acolha, pergunte objetivamente o que precisam e tente resolver. Só responda ENCAMINHAR_HUMANO quando '
    'faltar dado oficial, houver risco/ação exclusiva da equipe, conferência de pagamento, troca/correção de acesso ou plano, '
    'ativação manual, problema do fornecedor, ou quando suas orientações não resolverem. Ao escalar, responda somente esse token; '
    'o sistema envia ao especialista o resumo da conversa.'
)

INTRO='🤖 Olá! Sou o *Shelby*, assistente virtual da Shelby Systems. Vou te ajudar agora mesmo — se precisar, chamo um especialista da nossa equipe.'

HUMAN_WORDS=re.compile(r'\b(atendente|humano|humana|pessoa real|algu[eé]m de verdade|falar com (um|uma|o|a)?\s*(atendente|pessoa|humano|suporte|equipe|dono|respons[aá]vel))\b',re.I)
_BAD_PAYMENT=re.compile(r'\b(seu|o) pagamento (j[aá] )?(foi |est[aá] )?(confirmado|aprovado|recebido|identificado|compensado)\b',re.I)
_ASK_PASSWORD=re.compile(r'\b(envie|informe|mande|passe|digite|me diga|compartilhe)\b[^.\n]{0,40}\bsenha',re.I)

def provider(c):
    value=setting(c,'support_ai_provider')
    if value in PROVIDERS:return value
    return 'openai' if setting(c,'support_ai_key') else 'gemini'

def model_for(c,prov=None):
    prov=prov or provider(c)
    model=(setting(c,'support_ai_model') or '').strip()
    # Modelo vazio ou padrão de outro provedor: usa o padrão do provedor escolhido.
    if not model or model in RETIRED_MODELS or any(model==p['model'] for k,p in PROVIDERS.items() if k!=prov):
        return PROVIDERS[prov]['model']
    return model

def enabled(c):
    return setting(c,'support_ai_enabled')=='true' and bool(setting(c,'support_ai_key'))

def status(c):
    prov=provider(c)
    ligada=setting(c,'support_ai_enabled')=='true'
    chave=bool(setting(c,'support_ai_key'))
    if not ligada:
        aviso='A IA está desligada: ligue o interruptor Habilitar Assistente IA e salve. Sem isso, Tirar dúvidas e Suporte vão direto para a equipe.'
    elif not chave:
        aviso='Falta a chave da IA: cole a chave do provedor e salve. Sem chave, Tirar dúvidas e Suporte vão direto para a equipe.'
    else:
        aviso=''
    return {'enabled':ligada and chave,'switch_on':ligada,'key_configured':chave,
            'provider':prov,'provider_label':PROVIDERS[prov]['label'],'model':model_for(c,prov),'warning':aviso}

def test_connection(c):
    """Teste rápido pelo painel: resultado claro em português, sem expor a chave."""
    st=status(c)
    if st['warning']:
        return {'ok':False,'message':'⚠️ '+st['warning'],'provider_label':st['provider_label'],'model':st['model']}
    try:
        answer=call_model(c,[{'role':'user','content':'Responda somente: OK'}])
    except httpx.HTTPStatusError as exc:
        code=exc.response.status_code if exc.response is not None else 0
        if code in (400,404):
            msg=f"❌ O provedor recusou o modelo {st['model']}. Deixe o campo Modelo vazio para usar o padrão do {st['provider_label']} e salve de novo."
        elif code in (401,403):
            msg=f"❌ Chave recusada pelo {st['provider_label']}. Gere uma chave nova, cole no campo Chave da IA e salve."
        elif code==429:
            msg=f"⚠️ Limite do {st['provider_label']} atingido por agora. Aguarde um pouco e teste de novo; a chave pode estar certa."
        else:
            msg=f"❌ O {st['provider_label']} respondeu com erro ({code or 'sem código'}). Confira provedor, modelo e chave, salve e teste de novo."
        return {'ok':False,'message':msg,'provider_label':st['provider_label'],'model':st['model']}
    except Exception:
        return {'ok':False,'message':'❌ Não consegui falar com o provedor de IA agora (rede ou chave ilegível). Confira a chave, salve e teste de novo.',
                'provider_label':st['provider_label'],'model':st['model']}
    if not answer or answer==HANDOFF_TOKEN:
        return {'ok':False,'message':'⚠️ O provedor respondeu vazio. Deixe o Modelo vazio, salve e teste de novo.',
                'provider_label':st['provider_label'],'model':st['model']}
    return {'ok':True,'message':f"✅ IA funcionando: {st['provider_label']} · modelo {st['model']}. Ela já responde em Tirar dúvidas e Suporte antes de chamar a equipe.",
            'provider_label':st['provider_label'],'model':st['model']}

def max_rounds(c):
    value=setting(c,'support_ai_max_rounds','6')
    return max(1,min(int(value),20)) if str(value).isdigit() else 6

def min_attempts(c):
    value=setting(c,'support_ai_min_attempts','2')
    return max(1,min(int(value),10)) if str(value).isdigit() else 2

def wants_human(text):
    return bool(HUMAN_WORDS.search(text or ''))

_FILLER=set('''quero queria gostaria falar fala com um uma uns o a os as por favor pfv pf pfvr agora ja já logo eu me de do da
verdade ser atendido atendida atendimento so só nao não robo robô bot pode poderia chama chamar chame passa passar manda mandar
preciso urgente sim aí ai alguem alguém pessoa real humano humana atendente suporte equipe dono responsavel responsável
vc você voce cadê cade tem algum alguma aqui isso ok oi olá ola bom boa dia tarde noite tá ta to tô estou e é'''.split())

def pure_insistence(text):
    """Pedido de atendente sem descrever o problema (ex.: "quero falar com um atendente agora")."""
    words=[w for w in re.findall(r'[A-Za-zÀ-ÿ0-9]+',(text or '').casefold()) if w not in _FILLER and len(w)>=3]
    return len(words)<3

def remember(state,role,content):
    history=state.get('ai_history') or []
    history.append({'role':role,'content':cut(clean(content),1200)})
    state['ai_history']=history[-12:]

def transcript(state,limit=8):
    """Resumo legível do que a IA já tentou, para a equipe."""
    lines=[]
    for item in (state.get('ai_history') or [])[-limit:]:
        who='Cliente' if item.get('role')=='user' else 'IA'
        lines.append(who+': '+cut(re.sub(r'\s+',' ',clean(item.get('content',''))),300))
    return '\n'.join(lines)

def _money(cents):
    return f'R$ {int(cents)/100:.2f}'.replace('.',',')

def _validity_label(value):
    from .flow import validity
    v=validity(value)
    return 'dentro da validade' if v else 'vencido' if v is False else 'a confirmar'

def knowledge(c,customer,channel):
    """Base de conhecimento com dados reais; nada aqui é inventado pela IA."""
    from .flow import PERIODS, BRANDS, PITCH
    from .trial_flow import PLATFORMS, available_trials
    from .flow import HOME, PRODUCTS, SERVICES, TV_SERVICES, SERVICE_MENUS, SERVICE_LABELS
    def labels(menu): return ', '.join(label for _,label in menu if label!='↩️ Menu principal')
    service_lines=[]
    for action,label in SERVICES:
        if action in SERVICE_MENUS:
            service_lines.append(f'- {label}: '+labels(SERVICE_MENUS[action]))
    parts=['SOBRE A SHELBY SYSTEMS: '+PITCH+' A Shelby também oferece produtos digitais e serviços de tecnologia, conforme as categorias do menu atual.',
           'MENU PRINCIPAL ATUAL (nesta ordem; não altere nem cite botões antigos): '+labels(HOME)+'. O cliente pode digitar "menu" a qualquer momento.',
           'PRODUTOS: '+labels(PRODUCTS)+'. App TV reúne aplicativos cadastrados com preço/validade quando houver. '
           'Apps modificados, Fluxos prontos, Cursos e eBooks, Prompts para IA e Scripts estão em preparação no fluxo atual: '
           'não invente item, preço, prazo de lançamento ou entrega; oriente a abrir a categoria ou falar pelo Suporte.',
           'SERVIÇOS: '+labels(SERVICES)+'.\n'+'\n'.join(service_lines)+'\n'
           'Não há preço oficial de serviço nesta base salvo informação do proprietário abaixo; para projeto sob medida, colete necessidade, prazo e faixa de investimento.',
           'SERVIÇOS TV: '+labels(TV_SERVICES)+'. TV Live é o caminho do teste/planos de TV no fluxo atual; Planos mostra contratação; '
           'Sou cliente leva à Área do Cliente; Suporte ao cliente abre as opções de suporte.',
           'ÁREA DO CLIENTE NO CHAT (quem já é cliente): Meu plano e validade, Reenviar meus acessos, Renovar, Meus pagamentos e 🛠️ Suporte. '
           'A identificação é pelo contato vinculado, sem pedir senha ao cliente.',
           'SUPORTE NO CHAT: Problema com meu acesso, Travamentos ou conteúdo, Ajuda com aplicativo, Pagamento ou pedido e Suporte. '
           'Estrutura atual: menu principal mantém Produtos, Serviços, Área do Cliente e 🛠️ Suporte; dentro de Produtos/Serviços e categorias há ❓ Tirar dúvidas no fim para novos clientes; quem já é cliente encontra 🛠️ Suporte dentro da Área do Cliente. A IA entra somente por esses botões, depois que a pessoa descreve; texto livre no meio da navegação não chama a IA.']
    from .tutorials import knowledge_lines
    parts.append(knowledge_lines(c))
    plans=c.execute('SELECT tier,devices,days,price FROM plans WHERE active=1 AND price>0 AND tier!="" ORDER BY tier,devices,days').fetchall()
    if plans:
        parts.append('PLANOS ATIVOS (preços oficiais):\n'+'\n'.join(f'- {p["tier"]} · {p["devices"]} dispositivo(s) · {PERIODS.get(p["days"],str(p["days"])+" dias")} · {_money(p["price"])}' for p in plans))
    else:
        parts.append('PLANOS: nenhum preço cadastrado. Não informe valores; ofereça a equipe.')
    apps=c.execute('SELECT name,price,validity,brands,instructions,store_url,license_type,trial_days FROM apps WHERE active=1').fetchall()
    if apps:
        lines=[]
        for a in apps:
            line=f'- {a["name"]}: licença {a["validity"] or "a confirmar"}'+(f', ativação {_money(a["price"])}' if a['price'] else '')+(f', marcas/aparelhos: {a["brands"]}' if a['brands'] else '')
            if a['store_url']:line+=f', loja: {a["store_url"]}'
            if a['instructions']:line+=f'\n  Instruções: {a["instructions"][:600]}'
            lines.append(line)
        parts.append('APLICATIVOS CADASTRADOS:\n'+'\n'.join(lines))
    devices=['Smart TV ('+', '.join(b for b in BRANDS if b!='Outra marca')+')']+[f'{k}: '+', '.join(v for _,v in opts) for k,opts in PLATFORMS.items()]
    parts.append('DISPOSITIVOS ATENDIDOS PELO FLUXO: '+' | '.join(devices)+'. Compatibilidade exata depende do aplicativo cadastrado.')
    from .payments import automatic_enabled
    pay='Pagamento por Pix gerado no próprio bot ao contratar ou renovar'+(' (confirmação automática).' if automatic_enabled(c) else ' (o cliente envia o comprovante e a equipe confere).')
    if setting(c,'pix_name'):pay+=f' Recebedor: {setting(c,"pix_name")}.'
    if setting(c,'pix_bank'):pay+=f' Banco: {setting(c,"pix_bank")}.'
    parts.append('PAGAMENTO: '+pay+' Não informe chave Pix avulsa; oriente a usar o menu para gerar o Pix do pedido.')
    parts.append('TESTE GRATUITO: '+('disponível em Serviços → Serviços TV → TV Live: o cliente escolhe o aparelho, o aplicativo gratuito e a modalidade; os dados de acesso chegam no chat. '
                 'Um único teste por novo cliente com telefone verificado; quem já é ou foi cliente não tem novo teste. A duração aparece na modalidade escolhida.' if available_trials(c) else 'no momento é liberado somente pela equipe.'))
    parts.append('RENOVAÇÃO E VALIDADE: o cliente renova pela 👤 Área do Cliente → Renovar, escolhe o período e paga o Pix do pedido. '
                 'A validade atual do cliente aparece em 👤 Área do Cliente → Meu plano e validade.')
    links=[]
    if setting(c,'support_group_url'):links.append('Grupo de suporte para clientes: '+setting(c,'support_group_url'))
    if setting(c,'support_phone'):links.append('Contato de suporte: '+setting(c,'support_phone'))
    if links:parts.append('LINKS:\n'+'\n'.join(links))
    parts.append(hours.ai_context(c))
    if customer:
        info=[f'Nome: {customer["name"]}']
        if customer['ever_client']:
            info.append(f'Cliente: sim · plano {customer["plan"] or "a confirmar"} · {customer["devices"] or 1} dispositivo(s) · vencimento {customer["expires"] or "a confirmar"} ({_validity_label(customer["expires"])})')
        else:
            info.append('Cliente: ainda não contratou')
        trial=c.execute('SELECT status,expires FROM trials WHERE customer_id=?',(customer['id'],)).fetchone()
        if trial:info.append(f'Teste: {trial["status"]}'+(f' · vence {trial["expires"]}' if trial['expires'] else ''))
        statuses={'awaiting_payment':'aguardando Pix','review':'aguardando conferência da equipe','paid':'pagamento confirmado pela equipe','fulfilled':'entregue','cancelled':'cancelado'}
        orders=c.execute('SELECT id,amount,status,purpose,created FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT 5',(customer['id'],)).fetchall()
        if orders:info.append('Pedidos recentes: '+'; '.join(f'#{o["id"]} · {o["purpose"] or "pedido"} · {_money(o["amount"] or 0)} · {statuses.get(o["status"],o["status"])}' for o in orders))
        parts.append('DADOS DESTE CLIENTE (somente leitura):\n'+'\n'.join(info))
    parts.append('CANAL: '+('WhatsApp' if channel=='whatsapp' else 'Telegram'))
    extra=setting(c,'support_ai_knowledge').strip()
    if extra:parts.append('INFORMAÇÕES DO PROPRIETÁRIO (FAQ/serviços):\n'+extra[:8000])
    return '\n\n'.join(parts)[:18000]

def system_prompt(c,customer,channel,waiting=False):
    rules=('Regras fixas: responda em português do Brasil, em no máximo 1200 caracteres, com uma resposta completa e um próximo passo claro. Use somente a base abaixo e o histórico. '
           'Nunca invente preços, compatibilidade, prazos ou validade. Nunca peça senhas, códigos, fotos ou áudios. '
           'Nunca confirme pagamentos, não libere acessos ou testes e não prometa ações da equipe. Não cite nomes técnicos de fornecedores. ''Não diga que executou uma ação no sistema; os botões exibidos abaixo da sua resposta executam o caminho no fluxo. ''Se a informação não estiver na base, diga que não tem esse dado confirmado e ofereça o Suporte, sem chutar. '
           f'Se não souber, se for preciso uma ação humana ou se o cliente insistir em falar com uma pessoa, responda somente {HANDOFF_TOKEN}.')
    if waiting:
        rules+=' O cliente já está na fila de atendimento humano e a equipe foi avisada; ajude apenas com orientações e lembre que um atendente continuará a conversa.'
    instructions=setting(c,'support_ai_instructions') or DEFAULT_INSTRUCTIONS
    return instructions+'\n\n'+rules+'\n\nBASE DE CONHECIMENTO:\n'+knowledge(c,customer,channel)

def call_model(c,messages):
    """Chama o provedor configurado. Qualquer falha vira ENCAMINHAR_HUMANO."""
    prov=provider(c)
    cfg=PROVIDERS[prov]
    model=model_for(c,prov)
    body={'model':model,'messages':messages,cfg['tokens_field']:900,'temperature':0.25}
    if prov=='gemini':
        # Raciocínio interno consome tokens; no 2.5 Flash é desligado, nos demais fica baixo.
        body['reasoning_effort']='none' if model.startswith('gemini-2.5-flash') else 'medium'
        body[cfg['tokens_field']]=1800
    elif prov=='groq' and model.startswith('openai/gpt-oss'):
        body['reasoning_effort']='medium'
        body[cfg['tokens_field']]=1800
    with httpx.Client(timeout=30) as client:
        r=client.post(cfg['url'],headers={'Authorization':'Bearer '+decrypt(setting(c,'support_ai_key')),'Content-Type':'application/json'},json=body)
        r.raise_for_status()
        content=r.json()['choices'][0]['message']['content']
    return (content or HANDOFF_TOKEN).strip()[:3000]

def safe_answer(answer):
    if not answer or HANDOFF_TOKEN in answer or _BAD_PAYMENT.search(answer) or _ASK_PASSWORD.search(answer):
        return HANDOFF_TOKEN
    return answer

def _usage_allowed(c,customer,peer):
    usage_key='ai_usage:'+datetime.now(ZoneInfo('America/Sao_Paulo')).date().isoformat()+':'+str(customer['id'] if customer else peer)
    used=int(setting(c,usage_key,'0') or 0)
    limit=int(setting(c,'support_ai_daily_limit','20') or 20)
    if used>=limit:return False
    c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(usage_key,str(used+1)))
    return True

def waiting_allowed(c,ticket):
    """IA durante a espera: desligada por decisão do proprietário.

    A IA só atua dentro do caminho de Suporte, antes do encaminhamento.
    Depois que o chamado abre, quem responde é a equipe. A configuração
    antiga support_ai_while_waiting fica sem efeito.
    """
    return False

def assist(channel,peer,job,question,waiting=False):
    answer=HANDOFF_TOKEN
    with db() as c:
        conv=c.execute('SELECT * FROM conversations WHERE channel=? AND peer=?',(channel,peer)).fetchone()
        if not conv or (conv['paused'] and not waiting) or (waiting and not conv['paused']):
            return
        state=json.loads(conv['state'])
        if state.get('ai_job')!=job:
            return
        identity=c.execute('SELECT customer_id FROM identities WHERE channel=? AND peer=?',(channel,peer)).fetchone()
        customer=c.execute('SELECT * FROM customers WHERE id=?',(identity['customer_id'],)).fetchone() if identity else None
        from .master import is_master
        dono=is_master(c,{'channel':channel,'peer':peer,'verified_phone':(customer['phone'] if customer else '')})
        allowed=enabled(c) and (dono or _usage_allowed(c,customer,peer))
        messages=None
        if allowed:
            messages=[{'role':'system','content':system_prompt(c,customer,channel,waiting)}]
            if state.get('faq_context'):
                messages.append({'role':'system','content':f"CONTEXTO DESTA CONVERSA: o cliente tocou em ❓ Tirar dúvidas dentro de {state['faq_context']}. Responda já nesse contexto, sem perguntar de qual opção ele veio."})
            for item in (state.get('ai_history') or [])[-10:]:
                if item.get('role') in ('user','assistant') and item.get('content'):
                    messages.append({'role':item['role'],'content':item['content']})
            if not messages[-1:] or messages[-1]['role']!='user' or messages[-1]['content']!=question[:1200]:
                messages.append({'role':'user','content':question[:2000]})
    if allowed and messages:
        try:
            with db() as c:
                answer=call_model(c,messages)
        except Exception:
            answer=HANDOFF_TOKEN
    answer=safe_answer(answer)
    with db() as c:
        conv=c.execute('SELECT * FROM conversations WHERE channel=? AND peer=?',(channel,peer)).fetchone()
        state=json.loads(conv['state']) if conv else {}
        if answer!=HANDOFF_TOKEN and conv and state.get('ai_job')==job:
            from .tutorials import append_tutorial
            history=' '.join(i.get('content','') for i in (state.get('ai_history') or []) if i.get('role')=='user')
            answer=append_tutorial(c,answer,text=question+' '+history+' '+str(state.get('faq_context') or ''),category=str(state.get('faq_tutorial_category') or ''),
                device=' '.join(str(state.get(k) or '') for k in ('brand','trial_device','platform')),
                app=str(state.get('app_name') or ''))
        if not conv or state.get('ai_job')!=job:
            return
        state.pop('ai_job',None)
        if waiting:
            ticket=c.execute('SELECT * FROM tickets WHERE channel=? AND peer=? AND status="open" ORDER BY id DESC LIMIT 1',(channel,peer)).fetchone()
            if not conv['paused'] or state.get('await')!='ai_waiting' or not waiting_allowed(c,ticket):
                c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
                return
            state.pop('await',None)
            if answer==HANDOFF_TOKEN:
                text=f'👤 Sua solicitação #{ticket["id"]} já está com nossa equipe, que foi avisada e continuará o atendimento por aqui. Obrigado pela paciência!'
            else:
                remember(state,'assistant',answer)
                text=answer+f'\n\n👤 Um atendente já foi notificado (#{ticket["id"]}) e continuará a conversa por aqui.'
            c.execute('INSERT INTO support_messages(ticket_id,direction,text,created) VALUES(?,"ai",?,?)',(ticket['id'],text,time.time()))
            c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
            queue(c,channel,peer,text,kind='support')
            return
        if conv['paused'] or state.get('await')!='ai_pending':
            return
        if answer==HANDOFF_TOKEN:
            escalate(c,channel,peer,customer,state,question,'IA encaminhou para a equipe')
        else:
            remember(state,'assistant',answer)
            state['ai_attempts']=int(state.get('ai_attempts',0))+1
            state['await']='support_problem'
            rounds,limit=int(state.get('ai_rounds',0)),max_rounds(c)
            options=suggestions(c,customer,question+' '+answer)+[['ai_ok','✅ Resolvido, obrigado'],['support:human','🛠️ Suporte'],['home','↩️ Menu principal']]
            footer='Ficou alguma dúvida? É só responder aqui.' if rounds<limit else 'Se ainda não resolveu, toque em 🛠️ Suporte que um especialista continua daqui.'
            text=answer+'\n\n'+footer
            state['options']=options
            c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
            queue(c,channel,peer,text,options,kind='support')

_SUGGEST=[
    (re.compile(r'(reenviar|mandar de novo|perdi).{0,30}(acesso|login|usu[aá]rio)|meus acessos|dados de acesso',re.I),'ca_access','🔑 Reenviar meus acessos'),
    (re.compile(r'(meu plano|minha validade|quando vence|vencimento|quantos dias faltam)',re.I),'ca_plan','📅 Meu plano e validade'),
    (re.compile(r'(meus pagamentos|hist[oó]rico de pagamento|pedido #?\d+|status do pedido|comprovante|paguei|pix.{0,30}(n[aã]o caiu|n[aã]o confirmou|conferir)|conferir.{0,20}pagamento)',re.I),'support:payment','💳 Pagamento ou pedido'),
    (re.compile(r'\b(renov)',re.I),'renew','🔄 Renovar'),
    (re.compile(r'\b(teste|testar|experimentar|gr[aá]tis|degusta)',re.I),'trial_start','📺 TV Live · teste'),
    (re.compile(r'\b(plano|planos|pre[cç]o|valor|valores|custa|contratar|assinar|assinatura|pacote|mensalidade)',re.I),'plans','💳 Ver planos'),
    (re.compile(r'(app tv|aplicativo pago|ativa[cç][aã]o do (app|aplicativo)|licen[cç]a do (app|aplicativo))',re.I),'apps','📺 App TV'),
    (re.compile(r'(apps modificados|fluxos prontos|cursos?|ebooks?|prompts?|scripts?)',re.I),'products','🛍️ Produtos'),
    (re.compile(r'(programa[cç][aã]o|desenvolvimento|web design|landing|site|loja virtual|automa[cç][aã]o|whatsapp|typebot|n8n|manuten[cç][aã]o|formata[cç][aã]o|consultoria|projeto sob medida)',re.I),'services','💼 Serviços'),
    (re.compile(r'(minha conta|[aá]rea do cliente)',re.I),'client_area','👤 Área do Cliente'),
]

def suggestions(c,customer,text):
    """Até 2 botões existentes ligados à intenção, sem mudar o fluxo/listmenu."""
    from .trial_flow import available_trials
    out=[]
    client=bool(customer and customer['ever_client'])
    identified=bool(customer)
    for pattern,action,label in _SUGGEST:
        if len(out)>=2 or not pattern.search(text or ''):continue
        if action=='trial_start' and (client or not available_trials(c)):continue
        if action in ('ca_access','ca_plan','renew','client_area') and not client:continue
        if action=='support:payment' and not identified:continue
        if action=='plans' and client and any(a=='renew' for a,_ in out):continue
        if [action,label] not in out:out.append([action,label])
    return out

def escalate(c,channel,peer,customer,state,question,reason):
    """Encaminha ao humano levando o resumo do que a IA tentou."""
    category=state.get('ai_category') or 'Suporte após IA'
    summary=transcript(state)
    history=list(state.get('ai_history') or [])
    state.pop('await',None)
    for key in ('ai_job','ai_history','ai_rounds','ai_category','ai_attempts','human_requested','insist','support_path'):
        state.pop(key,None)
    tid=handoff(c,channel,peer,customer,category,f'Motivo do encaminhamento: {reason}\nÚltima mensagem: {cut(clean(question),800)}',ai_summary=summary,history=history)
    text=handoff_reply(c,tid,state,intro=f'✅ Solicitação #{tid} encaminhada a um especialista da nossa equipe, com o resumo da nossa conversa.')
    state['options']=[]
    c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
    queue(c,channel,peer,text,[],kind='support')
    return tid

def recado_confirmation(c,tid):
    return (f'📝 *Recado registrado!* Seu atendimento é o #{tid}.\n'
            f'Nosso especialista retorna {hours.return_label(c)} e continua por aqui, com tudo que você explicou. '
            'Se quiser, pode complementar com mais detalhes. Obrigado pela paciência! 💙')

def handoff_reply(c,tid,state,intro='',recado=None):
    """Mensagem ao cliente após abrir o chamado. Fora do horário, pede (ou registra) o recado."""
    ticket=c.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone()
    if not ticket or not ticket['offline']:
        extra=''
        return (intro or f'✅ Solicitação #{tid} registrada.')+' Um atendente continuará por aqui.'+extra+'\n'+hours.status_message(c)
    if recado and clean(recado).strip():
        add_recado(c,ticket,recado)
        state.pop('await',None)
        return recado_confirmation(c,tid)
    state['await']='recado'
    return (f'🌙 Neste momento nossa equipe humana está offline. Retornamos {hours.return_label(c)}.\n\n'
            f'✍️ *Deixe seu recado* aqui, com o máximo de detalhes (texto, foto ou áudio). Ele fica registrado no atendimento #{tid} '
            'e nosso especialista continua a conversa assim que voltarmos.\n'
            f'🕘 Horário de atendimento: {hours.summary(c)} (Brasília).')
