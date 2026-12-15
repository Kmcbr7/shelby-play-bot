"""v2.5.3 · Assistente IA Shelby (IA primeiro, humano quando necessário).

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

DEFAULT_INSTRUCTIONS=(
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
    parts=['SOBRE A SHELBY SYSTEMS: '+PITCH+' Serviço online de entretenimento para TV: canais ao vivo, esportes, filmes, séries, infantil e documentários, '
           'em Smart TV, TV Box, celular, tablet e computador, conforme a compatibilidade do aplicativo.',
           'MENU DO BOT (o cliente toca no botão): 🎁 Experimentar (teste grátis) · 💳 Planos e contratação (escolhe plano e gera o Pix) · '
           '👤 Área do Cliente (meu plano e validade, reenviar meus acessos, renovar, meus pagamentos, suporte; identifica o cliente pelo próprio número, sem senha) · '
           '🔄 Renovar acesso · 📲 Apps premium (ativação de aplicativos pagos, licença separada da assinatura) · 🛠 Suporte. '
           'O cliente pode digitar "menu" a qualquer momento.']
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
    parts.append('TESTE GRATUITO: '+('disponível pelo botão 🎁 Experimentar: o cliente escolhe o aparelho, o aplicativo gratuito e a modalidade; os dados de acesso chegam no chat. '
                 'Um único teste por novo cliente com telefone verificado; quem já é ou foi cliente não tem novo teste. A duração aparece na modalidade escolhida.' if available_trials(c) else 'no momento é liberado somente pela equipe.'))
    parts.append('RENOVAÇÃO E VALIDADE: o cliente renova pelo botão 🔄 Renovar acesso ou pela 👤 Área do Cliente, escolhe o período e paga o Pix do pedido. '
                 'A validade atual do cliente aparece em 👤 Área do Cliente → Meu plano e validade.')
    links=[]
    if setting(c,'support_group_url'):links.append('Grupo de suporte para clientes: '+setting(c,'support_group_url'))
    if setting(c,'magic_store_url'):links.append('MagicTV Player na Google Play: '+setting(c,'magic_store_url'))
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
        orders=c.execute('SELECT id,amount,status FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT 3',(customer['id'],)).fetchall()
        if orders:info.append('Pedidos: '+'; '.join(f'#{o["id"]} {_money(o["amount"])} {statuses.get(o["status"],o["status"])}' for o in orders))
        parts.append('DADOS DESTE CLIENTE (somente leitura):\n'+'\n'.join(info))
    parts.append('CANAL: '+('WhatsApp' if channel=='whatsapp' else 'Telegram'))
    extra=setting(c,'support_ai_knowledge').strip()
    if extra:parts.append('INFORMAÇÕES DO PROPRIETÁRIO (FAQ/serviços):\n'+extra[:8000])
    return '\n\n'.join(parts)[:18000]

def system_prompt(c,customer,channel,waiting=False):
    rules=('Regras fixas: responda em português do Brasil, em no máximo 900 caracteres. Use somente a base abaixo. '
           'Nunca invente preços, compatibilidade, prazos ou validade. Nunca peça senhas, códigos, fotos ou áudios. '
           'Nunca confirme pagamentos, não libere acessos ou testes e não prometa ações da equipe. Não cite nomes técnicos de fornecedores. '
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
    body={'model':model,'messages':messages,cfg['tokens_field']:600,'temperature':0.3}
    if prov=='gemini':
        # Raciocínio interno consome tokens; no 2.5 Flash é desligado, nos demais fica baixo.
        body['reasoning_effort']='none' if model.startswith('gemini-2.5-flash') else 'low'
        body[cfg['tokens_field']]=1200
    elif prov=='groq' and model.startswith('openai/gpt-oss'):
        body['reasoning_effort']='low'
        body[cfg['tokens_field']]=1200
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
    """IA durante a espera: só com a opção ligada, chamado aberto, não assumido e sem resposta humana."""
    if not ticket or ticket['status']!='open' or setting(c,'support_ai_while_waiting')!='true' or not enabled(c):
        return False
    if 'assumed' in ticket.keys() and ticket['assumed']:
        return False
    return not c.execute('SELECT 1 FROM support_messages WHERE ticket_id=? AND direction="outgoing" LIMIT 1',(ticket['id'],)).fetchone()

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
        allowed=enabled(c) and _usage_allowed(c,customer,peer)
        messages=None
        if allowed:
            messages=[{'role':'system','content':system_prompt(c,customer,channel,waiting)}]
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
            queue(c,channel,peer,text)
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
            options=suggestions(c,customer,question+' '+answer)+[['ai_ok','✅ Resolvido, obrigado'],['support:human','👤 Falar com atendente'],['home','↩️ Menu principal']]
            footer='Ficou alguma dúvida? É só responder aqui.' if rounds<limit else 'Se ainda não resolveu, toque em 👤 Falar com atendente que um especialista continua daqui.'
            text=answer+'\n\n'+footer
            state['options']=options
            c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
            queue(c,channel,peer,text,options)

_SUGGEST=[
    (re.compile(r'\b(teste|testar|experimentar|gr[aá]tis|degusta)',re.I),'trial_start','🎁 Experimentar'),
    (re.compile(r'\b(plano|planos|pre[cç]o|valor|valores|custa|contratar|assinar|assinatura|pacote|mensalidade)',re.I),'plans','💳 Ver planos'),
    (re.compile(r'(minha conta|meu plano|validade|vencimento|venc[ei]|meus acessos|reenviar|[aá]rea do cliente|meus pagamentos)',re.I),'client_area','👤 Área do Cliente'),
    (re.compile(r'\b(renov)',re.I),'renew','🔄 Renovar acesso'),
    (re.compile(r'(apps? premium|ativa[cç][aã]o do (app|aplicativo)|licen[cç]a do (app|aplicativo)|aplicativo pago)',re.I),'apps','📲 Apps premium'),
]

def suggestions(c,customer,text):
    """Até 2 botões do menu ligados ao assunto da conversa, para o cliente seguir sem digitar."""
    from .trial_flow import available_trials
    out=[]
    client=bool(customer and customer['ever_client'])
    for pattern,action,label in _SUGGEST:
        if len(out)>=2 or not pattern.search(text or ''):continue
        if action=='trial_start' and (client or not available_trials(c)):continue
        if action in ('client_area','renew') and not client:continue
        if action=='plans' and client and any(a=='renew' for a,_ in out):continue
        if [action,label] not in out:out.append([action,label])
    return out

def escalate(c,channel,peer,customer,state,question,reason):
    """Encaminha ao humano levando o resumo do que a IA tentou."""
    category=state.get('ai_category') or 'Suporte após IA'
    summary=transcript(state)
    history=list(state.get('ai_history') or [])
    state.pop('await',None)
    for key in ('ai_job','ai_history','ai_rounds','ai_category','ai_attempts','human_requested','insist'):
        state.pop(key,None)
    tid=handoff(c,channel,peer,customer,category,f'Motivo do encaminhamento: {reason}\nÚltima mensagem: {cut(clean(question),800)}',ai_summary=summary,history=history)
    text=handoff_reply(c,tid,state,intro=f'✅ Solicitação #{tid} encaminhada a um especialista da nossa equipe, com o resumo da nossa conversa.')
    state['options']=[]
    c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
    queue(c,channel,peer,text,[])
    return tid

def recado_confirmation(c,tid):
    return (f'📝 *Recado registrado!* Seu atendimento é o #{tid}.\n'
            f'Nosso especialista retorna {hours.return_label(c)} e continua por aqui, com tudo que você explicou. '
            'Se quiser, pode complementar com mais detalhes. Obrigado pela paciência! 💙')

def handoff_reply(c,tid,state,intro='',recado=None):
    """Mensagem ao cliente após abrir o chamado. Fora do horário, pede (ou registra) o recado."""
    ticket=c.execute('SELECT * FROM tickets WHERE id=?',(tid,)).fetchone()
    if not ticket or not ticket['offline']:
        extra=' Enquanto isso, posso continuar tirando dúvidas por aqui.' if setting(c,'support_ai_while_waiting')=='true' and enabled(c) else ''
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
