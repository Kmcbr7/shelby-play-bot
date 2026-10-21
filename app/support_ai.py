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
from .notifications import handoff

HANDOFF_TOKEN='ENCAMINHAR_HUMANO'

PROVIDERS={
    'gemini':{'label':'Google Gemini (gratuito)','url':'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions','model':'gemini-2.5-flash','tokens_field':'max_tokens'},
    'openai':{'label':'OpenAI','url':'https://api.openai.com/v1/chat/completions','model':'gpt-4.1-mini','tokens_field':'max_completion_tokens'},
    'groq':{'label':'Groq (gratuito com limites)','url':'https://api.groq.com/openai/v1/chat/completions','model':'openai/gpt-oss-120b','tokens_field':'max_tokens'},
}

# Modelos desativados pelos provedores: trocados automaticamente pelo padrão atual.
# (Groq desligou os Llama 3.x em 16/08/2026; substituto recomendado: openai/gpt-oss-120b.)
RETIRED_MODELS={'llama-3.3-70b-versatile','llama-3.1-8b-instant','llama3-70b-8192','llama3-8b-8192'}

OLD_DEFAULT_INSTRUCTIONS='Oriente instalação e problemas de reprodução. Não invente compatibilidade, preços ou validade. Nunca solicite senhas. Se precisar de uma ação humana, responda ENCAMINHAR_HUMANO.'

DEFAULT_INSTRUCTIONS=(
    'Você é o Shelby, atendente virtual oficial da Shelby Play. Atenda com simpatia, educação e profissionalismo, '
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

INTRO='🤖 Olá! Sou o *Assistente IA Shelby*. Vou te ajudar agora mesmo — se precisar, encaminho para nossa equipe.'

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

def wants_human(text):
    return bool(HUMAN_WORDS.search(text or ''))

def remember(state,role,content):
    history=state.get('ai_history') or []
    history.append({'role':role,'content':str(content)[:1200]})
    state['ai_history']=history[-12:]

def transcript(state,limit=8):
    """Resumo legível do que a IA já tentou, para a equipe."""
    lines=[]
    for item in (state.get('ai_history') or [])[-limit:]:
        who='Cliente' if item.get('role')=='user' else 'IA'
        lines.append(who+': '+re.sub(r'\s+',' ',item.get('content',''))[:300])
    return '\n'.join(lines)

def _money(cents):
    return f'R$ {int(cents)/100:.2f}'.replace('.',',')

def _validity_label(value):
    from .flow import validity
    v=validity(value)
    return 'dentro da validade' if v else 'vencido' if v is False else 'a confirmar'

def knowledge(c,customer,channel):
    """Base de conhecimento com dados reais; nada aqui é inventado pela IA."""
    from .flow import support_hours, PERIODS, BRANDS
    from .trial_flow import PLATFORMS, available_trials
    parts=[]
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
    parts.append('TESTE GRATUITO: '+('disponível pelo botão 🎁 Experimentar, um único teste por novo cliente com telefone verificado.' if available_trials(c) else 'no momento é liberado somente pela equipe.'))
    links=[]
    if setting(c,'support_group_url'):links.append('Grupo de suporte para clientes: '+setting(c,'support_group_url'))
    if setting(c,'magic_store_url'):links.append('MagicTV Player na Google Play: '+setting(c,'magic_store_url'))
    if setting(c,'support_phone'):links.append('Contato de suporte: '+setting(c,'support_phone'))
    if links:parts.append('LINKS:\n'+'\n'.join(links))
    parts.append('HORÁRIO DA EQUIPE: seg–sex 08h–20h, sábado 09h–18h, domingo descanso (Brasília). Agora: '+support_hours())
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
            state['await']='support_problem'
            rounds,limit=int(state.get('ai_rounds',0)),max_rounds(c)
            options=[['ai_ok','✅ Resolvido, obrigado'],['support:human','👤 Falar com atendente'],['home','↩️ Menu principal']]
            footer='Ficou alguma dúvida? É só responder aqui. Se preferir, toque em 👤 Falar com atendente.' if rounds<limit else 'Se ainda não resolveu, toque em 👤 Falar com atendente que nossa equipe continua daqui.'
            text=answer+'\n\n'+footer
            state['options']=options
            c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
            queue(c,channel,peer,text,options)

def escalate(c,channel,peer,customer,state,question,reason):
    """Encaminha ao humano levando o resumo do que a IA tentou."""
    category=state.get('ai_category') or 'Suporte após IA'
    summary=transcript(state)
    state.pop('await',None)
    for key in ('ai_job','ai_history','ai_rounds','ai_category'):
        state.pop(key,None)
    tid=handoff(c,channel,peer,customer,category,f'Motivo do encaminhamento: {reason}\nÚltima mensagem: {question[:800]}',ai_summary=summary)
    extra=' Enquanto isso, posso continuar tirando dúvidas por aqui.' if setting(c,'support_ai_while_waiting')=='true' and enabled(c) else ''
    text=f'✅ Solicitação #{tid} encaminhada à nossa equipe, com o resumo da nossa conversa. Um atendente continuará por aqui.{extra}'
    from .flow import support_hours
    text+='\n'+support_hours()
    state['options']=[]
    c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
    queue(c,channel,peer,text,[])
    return tid
