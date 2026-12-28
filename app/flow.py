"""Fluxo compartilhado. Workers apenas apresentam listas ou botões."""
import json
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from .db import setting, queue, audit
from .notifications import handoff, notify
from .security import encrypt, decrypt
from .trial_flow import CLIENT_TRIALS, PLATFORMS, available_trials, app_matches, device_trials
from .master import is_master
from .resolve import is_command, run_command
from .payments import automatic_enabled, charge_for_order, public_link, expiration_minutes
from . import support_ai as sai
from . import hours
from .textsafe import ignored_peer, clean, media_label
from .notifications import add_recado
from .segmentation import record_interest

# Assuntos que sempre exigem uma pessoa da equipe (a IA não resolve).
HUMAN_ONLY = {'Troca de plano','Conferência de pagamento'}

def greeting_parts(hour):
    """Saudação conforme o horário de Brasília: (emoji, texto)."""
    if hour<5: return '🌌','Boa madrugada'
    if hour<12: return '☀️','Bom dia'
    if hour<18: return '🌤️','Boa tarde'
    return '🌙','Boa noite'

BACK = ['home','↩️ Menu principal']
FAQ_LABEL = '❓ Tirar dúvidas'
def faq(ctx): return [f'faq:{ctx}', FAQ_LABEL]
# Menu comercial reorganizado. Os identificadores dos fluxos antigos são preservados
# para manter a segmentação de teste, planos, renovação, apps e suporte.
HOME = [['products','🛍️ Produtos'],['services','💼 Serviços'],['client_area','👤 Área do Cliente'],['support','🛠️ Suporte']]
PRODUCTS = [['prodcat:bases_apps','📱 Bases de Apps'],['prodcat:ready_flows','🔄 Fluxos prontos'],['prodcat:courses_ebooks','🎓 Cursos e eBooks'],['prodcat:ai_prompts','🤖 Prompts para IA'],['prodcat:scripts','💻 Scripts'],faq('products'),BACK]
SERVICES = [['tv_services','📺 Serviços TV'],['programming','💻 Programação'],['development','🌐 Desenvolvimento'],['web_design','🎨 Web Design'],['automation','🤖 Bots e automações'],['pc_maintenance','🔧 Assistência Técnica'],['other_service','🧩 Outro serviço'],faq('services'),BACK]
TV_SERVICES = [['trial_start','📺 TV Live'],['plans','💳 Planos'],['client_shortcut','👤 Sou cliente'],faq('tv_services'),BACK]
PROGRAMMING = [['svc_programming:python','🐍 Python e scripts'],['svc_programming:web','🌐 Sistemas web'],['svc_programming:api','🔌 Integrações e APIs'],['svc_programming:database','🗃️ Banco de dados'],['svc_programming:fix','🛠️ Correção e melhorias'],['svc_programming:custom','🧩 Projeto personalizado'],faq('programming'),['services','↩️ Serviços'],BACK]
DEVELOPMENT = [['svc_development:system','⚙️ Sistemas e plataformas'],['svc_development:mobile','📱 Aplicativos mobile'],['svc_development:backend','🧠 Back-end e APIs'],['svc_development:frontend','🖥️ Front-end e painéis'],['svc_development:integration','🔗 Integrações de sistemas'],['svc_development:custom','🧩 Desenvolvimento personalizado'],faq('development'),['services','↩️ Serviços'],BACK]
WEB_DESIGN = [['svc_web_design:landing','🚀 Landing pages'],['svc_web_design:website','🌐 Sites institucionais'],['svc_web_design:store','🛍️ Lojas virtuais'],['svc_web_design:visual','🎨 Identidade visual'],['svc_web_design:responsive','📱 Design responsivo'],['svc_web_design:custom','🧩 Projeto personalizado'],faq('web_design'),['services','↩️ Serviços'],BACK]
AUTOMATION = [['group_robots','👑 Bot Gestor'],['svc_automation:whatsapp','💬 Automação para WhatsApp'],['svc_automation:typebot','🧩 Typebot'],['svc_automation:n8n','⚡ n8n e integrações'],['svc_automation:ai','🤖 IA para atendimento'],['svc_automation:workflow','🔄 Fluxos automatizados'],['svc_automation:custom','🧩 Automação personalizada'],faq('automation'),['services','↩️ Serviços'],BACK]
GROUP_ROBOTS = [['svc_group_robots:monthly','📅 Plano mensal para grupos'],['svc_group_robots:protection','🛡️ Proteção anti-link e anti-spam'],['svc_group_robots:welcome','👋 Boas-vindas e interações'],['svc_group_robots:forwarding','🔄 Encaminhamento entre canais'],['svc_group_robots:custom','🧩 Configuração sob medida'],faq('group_robots'),['automation','↩️ Bots e automações'],BACK]
PC_MAINTENANCE = [['svc_pc_maintenance:computer','🖥️ Computador'],['svc_pc_maintenance:notebook','💻 Notebook'],['svc_pc_maintenance:tvbox','📦 TV Box'],['svc_pc_maintenance:tv','📺 TV'],faq('pc_maintenance'),['services','↩️ Serviços'],BACK]
OTHER_SERVICE = [['svc_other_service:consulting','💡 Consultoria'],['svc_other_service:setup','⚙️ Configuração'],['svc_other_service:technical','🛠️ Suporte técnico'],['svc_other_service:project','📋 Projeto sob medida'],['svc_other_service:partnership','🤝 Parcerias'],['svc_other_service:custom','🧩 Outro serviço'],faq('other_service'),['services','↩️ Serviços'],BACK]
SERVICE_MENUS = {'programming': PROGRAMMING, 'development': DEVELOPMENT, 'web_design': WEB_DESIGN, 'automation': AUTOMATION, 'group_robots': GROUP_ROBOTS, 'pc_maintenance': PC_MAINTENANCE, 'other_service': OTHER_SERVICE}
SERVICE_LABELS = {'programming':'💻 Programação', 'development':'🌐 Desenvolvimento', 'web_design':'🎨 Web Design', 'automation':'🤖 Bots e automações', 'group_robots':'👑 Bot Gestor', 'pc_maintenance':'🔧 Assistência Técnica', 'other_service':'🧩 Outro serviço'}
SERVICE_ITEMS = {key: label for menu in SERVICE_MENUS.values() for key, label in menu if key.startswith('svc_')}

# ❓ Tirar dúvidas: item final de cada submenu. Ao tocar, a IA abre já sabendo
# o contexto daquela opção. Texto livre fora desse caminho não chama a IA.
FAQ_CONTEXTS = {
 'products':('Produtos','geral'),'apps':('Ativação de Apps Smart','app_tv'),'app':('Ativação de Apps Smart','app_tv'),
 'bases_apps':('Bases de Apps','bases_apps'),'modified_apps':('Bases de Apps','bases_apps'),'ready_flows':('Fluxos prontos','fluxos'),
 'courses_ebooks':('Cursos e eBooks','cursos_ebooks'),'ai_prompts':('Prompts para IA','prompts'),
 'scripts':('Scripts','scripts'),'services':('Serviços','geral'),
 'programming':('Programação','programacao'),'development':('Desenvolvimento','desenvolvimento'),
 'web_design':('Web Design','web_design'),'automation':('Bots e automações','bots_automacoes'),'group_robots':('Bot Gestor','robos_grupos'),
 'pc_maintenance':('Assistência Técnica','manutencao'),'other_service':('Outro serviço','outro_servico'),
 'tv_services':('Serviços TV','tv'),'plans':('Planos','tv'),'trial':('Teste gratuito TV Live','tv'),
 'geral':('Shelby Systems','geral'),
}
SERVICE_DETAILS = {
    'svc_programming:python':'Desenvolvimento em Python, scripts e ferramentas sob medida.',
    'svc_programming:web':'Criação e manutenção de sistemas web para sua operação.',
    'svc_programming:api':'Conexão entre sistemas, serviços externos e APIs.',
    'svc_programming:database':'Estruturação, consultas, correções e organização de bancos de dados.',
    'svc_programming:fix':'Análise de erros, ajustes e melhorias em projetos existentes.',
    'svc_programming:custom':'Explique sua ideia e receba uma orientação para o desenvolvimento.',
    'svc_development:system':'Sistemas completos para processos, clientes e operações.',
    'svc_development:mobile':'Aplicativos e experiências para celulares e tablets.',
    'svc_development:backend':'Serviços de back-end, regras de negócio e APIs.',
    'svc_development:frontend':'Interfaces, painéis administrativos e experiências digitais.',
    'svc_development:integration':'Integração entre plataformas, bancos e serviços.',
    'svc_development:custom':'Desenvolvimento de uma solução conforme sua necessidade.',
    'svc_web_design:landing':'Landing pages profissionais para apresentar e vender produtos ou serviços.',
    'svc_web_design:website':'Sites institucionais modernos, responsivos e organizados.',
    'svc_web_design:store':'Estrutura visual para lojas, catálogos e vendas online.',
    'svc_web_design:visual':'Organização visual, cores, tipografia e identidade da marca.',
    'svc_web_design:responsive':'Layout adaptado para celular, tablet e computador.',
    'svc_web_design:custom':'Design pensado para o objetivo específico do seu projeto.',
    'svc_automation:whatsapp':'Automação de atendimento, menus, respostas e processos no WhatsApp.',
    'svc_automation:typebot':'Fluxos Typebot para atendimento, captação e organização de clientes.',
    'svc_automation:n8n':'Workflows n8n, integrações e tarefas executadas automaticamente.',
    'svc_automation:ai':'IA para responder, classificar, orientar e encaminhar atendimentos.',
    'svc_automation:workflow':'Automação de rotinas e comunicação entre ferramentas.',
    'svc_automation:custom':'Automação planejada para o seu processo específico.',
    'svc_group_robots:monthly':'Robô de grupos por assinatura mensal, configurado para o seu grupo ou canal, com comandos de administração e proteções. Valor mensal a definir conforme o canal e a quantidade de grupos.',
    'svc_group_robots:protection':'Proteção do grupo contra links, spam e conteúdos indesejados, com regras ajustadas ao seu grupo. Valor mensal a definir conforme o canal e a quantidade de grupos.',
    'svc_group_robots:welcome':'Mensagem de boas-vindas, interações e comandos para os membros do grupo. Valor mensal a definir conforme o canal e a quantidade de grupos.',
    'svc_group_robots:forwarding':'Encaminhamento automático de mensagens de um grupo ou canal de origem para destinos no Telegram e no WhatsApp. Valor mensal a definir conforme origem e destinos.',
    'svc_group_robots:custom':'Configuração do robô de grupos conforme a necessidade do seu grupo ou canal. Valor mensal a definir após a análise do pedido.',
    'svc_pc_maintenance:computer':'Diagnóstico, formatação, otimização, rede, segurança e suporte para computador.',
    'svc_pc_maintenance:notebook':'Diagnóstico, formatação, otimização, rede, segurança e suporte para notebook.',
    'svc_pc_maintenance:tvbox':'Configuração, atualização, aplicativos, rede e diagnóstico da sua TV Box.',
    'svc_pc_maintenance:tv':'Configuração, aplicativos, rede, imagem, som e diagnóstico da sua TV.',
    'svc_other_service:consulting':'Conversa inicial para entender a melhor solução para o seu caso.',
    'svc_other_service:setup':'Configuração de ferramentas, contas e recursos digitais.',
    'svc_other_service:technical':'Ajuda técnica para uma necessidade que não esteja nas categorias.',
    'svc_other_service:project':'Organização de uma demanda completa sob medida.',
    'svc_other_service:partnership':'Converse sobre uma parceria ou trabalho conjunto.',
    'svc_other_service:custom':'Descreva o que você precisa e a equipe analisará.',
}
PITCH = '🚀 Produtos, serviços e automações com IA em um só lugar — atendimento rápido, marketing e suporte profissional.'
PLANS_BACK = ['plans','↩️ Voltar aos planos']
BRANDS = ['Samsung','LG','TCL','Philips','AOC','Sony','Hisense','Outra marca']
PERIODS = {30:'30 dias',90:'3 meses',180:'6 meses',365:'12 meses'}

def trial_status_message(trial):
    status=trial['status'] if trial else ''
    messages={
        'reserved':'⏳ Existe uma solicitação aguardando processamento. Ainda não há confirmação de geração.',
        'requesting':'⏳ Uma solicitação está em processamento no fornecedor. Ainda não recebemos a confirmação.',
        'review':'🔎 Uma tentativa anterior ficou sem confirmação de geração. Isso não significa que você recebeu ou usou o teste. Precisamos conferir no fornecedor antes de tentar novamente.',
        'generated':'✅ Já existe um teste com dados de acesso recebidos neste cadastro. O teste gratuito é permitido uma única vez por número.',
        'expired':'🔒 Há um registro de teste encerrado neste cadastro. Se você não recebeu o acesso, solicite a conferência da equipe.',
        'not_generated':'🎁 A tentativa anterior não gerou acesso, conforme conferência registrada. Seu teste gratuito continua disponível.',
    }
    return messages.get(status,'🔎 Há um registro anterior que precisa ser conferido pela equipe antes de uma nova tentativa.')

def money(cents):
    return f'R$ {cents / 100:.2f}'.replace('.',',')

def support_hours(c=None, now=None):
    """Aviso de horário da equipe humana, derivado de support_hours_json (v2.5.4)."""
    if isinstance(c, datetime):
        c, now = None, c
    return hours.status_message(c, now)

def validity(value):
    if not value:
        return None
    try:
        d=datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        for fmt in ['%d/%m/%Y %H:%M:%S','%d/%m/%Y']:
            try:
                d=datetime.strptime(value,fmt)
                break
            except ValueError:
                continue
        else:
            return None
    return (d if d.tzinfo else d.replace(tzinfo=ZoneInfo('America/Sao_Paulo'))).timestamp()>time.time()

GREETINGS={'oi','olá','ola','oie','bom dia','boa tarde','boa noite','iniciar','menu','ok','obrigado','obrigada','valeu','tchau','sim','não','nao'}

def looks_like_question(text,first_contact=True):
    """Texto livre que vale uma resposta da IA (não é saudação, número ou palavra solta)."""
    t=(text or '').strip()
    if not t or t.isdigit() or t.casefold().strip('!?.') in GREETINGS or len(re.findall(r'[A-Za-zÀ-ÿ]',t))<3:
        return False
    # v2.5.4: saudação seguida de poucas palavras ("boa noite pessoal") continua indo ao menu.
    rest=t.casefold()
    for _ in range(3):
        rest=re.sub(r'^(oi+e?|ol[aá]|opa|e a[ií]|bom dia|boa tarde|boa noite|tudo bem|tudo bom|tudo certo)[\s,!.?]*','',rest).strip()
    if rest!=t.casefold() and '?' not in t and len(re.findall(r'[a-zà-ÿ]{3,}',rest))<2:
        return False
    if first_contact:
        return '?' in t or (len(t.split())>=2 and len(t)>=8)
    return '?' in t or len(t.split())>=2 or len(t)>=12

def handle(c,event):
    channel,peer,eid=event['channel'],event['peer'],event['event_id']
    if ignored_peer(peer):
        # v2.5.4: canais (newsletter), listas de transmissão, status e grupos nunca viram atendimento.
        return None
    master=is_master(c,event)
    if c.execute('SELECT 1 FROM events WHERE channel=? AND event_id=?',(channel,eid)).fetchone():
        return None
    c.execute('INSERT INTO events VALUES(?,?)',(channel,eid))
    c.execute('INSERT OR IGNORE INTO conversations(channel,peer,last_seen) VALUES(?,?,?)',(channel,peer,time.time()))
    conv=c.execute('SELECT * FROM conversations WHERE channel=? AND peer=?',(channel,peer)).fetchone()
    identity=c.execute('SELECT customer_id FROM identities WHERE channel=? AND peer=?',(channel,peer)).fetchone()
    phone=event.get('verified_phone')
    customer=c.execute('SELECT * FROM customers WHERE id=?',(identity['customer_id'],)).fetchone() if identity else None
    if phone:
        owner=c.execute('SELECT * FROM customers WHERE phone=?',(phone,)).fetchone()
        if customer and owner and customer['id']!=owner['id']:
            # Não fundir automaticamente cadastros com histórico ou pedidos pendentes.
            has_history=any(c.execute(f'SELECT 1 FROM {table} WHERE customer_id=? LIMIT 1',(customer['id'],)).fetchone() for table in ('trials','orders','tickets'))
            if has_history:
                queue(c,channel,peer,'Este telefone já está ligado a outro cadastro. Solicite a conferência da equipe.',[['support','🛠 Suporte']])
                return None
            c.execute('DELETE FROM identities WHERE channel=? AND peer=?',(channel,peer))
            c.execute('DELETE FROM customers WHERE id=?',(customer['id'],))
            customer=owner
        elif customer and not customer['phone']:
            c.execute('UPDATE customers SET phone=?, contact_phone=? WHERE id=?',(phone,phone,customer['id']))
            customer=c.execute('SELECT * FROM customers WHERE id=?',(customer['id'],)).fetchone()
        elif not customer:
            if owner:
                customer=owner
            else:
                cid=c.execute('INSERT INTO customers(phone,name,contact_phone,first_seen) VALUES(?,?,?,?)',(phone,event.get('name','Cliente')[:100],phone,time.time())).lastrowid
                customer=c.execute('SELECT * FROM customers WHERE id=?',(cid,)).fetchone()
        elif customer['phone']!=phone:
            queue(c,channel,peer,'Esse contato não corresponde ao cadastro vinculado. Fale com a equipe.',[['support','🛠 Suporte']])
            return None
        c.execute('INSERT OR REPLACE INTO identities(channel,peer,customer_id) VALUES(?,?,?)',(channel,peer,customer['id']))
    elif not customer and channel in ('telegram', 'whatsapp'):
        # Cria um cadastro identificado pelo canal; telefone continua não verificado
        # quando o provedor não o disponibiliza (ex.: identificador LID).
        cid=c.execute('INSERT INTO customers(phone,name,first_seen) VALUES(NULL,?,?)',((event.get('name') or 'Cliente')[:100],time.time())).lastrowid
        c.execute('INSERT INTO identities(channel,peer,customer_id) VALUES(?,?,?)',(channel,peer,cid))
        customer=c.execute('SELECT * FROM customers WHERE id=?',(cid,)).fetchone()
    if customer and channel=='whatsapp' and customer['name']=='Cliente' and event.get('name') and event['name']!='Cliente':
        c.execute('UPDATE customers SET name=? WHERE id=?',(event['name'][:100],customer['id']))
        customer=c.execute('SELECT * FROM customers WHERE id=?',(customer['id'],)).fetchone()
    if customer and channel=='telegram' and event.get('username'):
        c.execute('UPDATE customers SET telegram_username=? WHERE id=?',(event['username'][:100],customer['id']))
        customer=c.execute('SELECT * FROM customers WHERE id=?',(customer['id'],)).fetchone()
    state=json.loads(conv['state'])
    expired=time.time()-conv['last_seen']>=600
    if expired:
        # O carrinho permanece; só a etapa interativa é reiniciada.
        state={k:v for k,v in state.items() if k in ['plan_id','tier','devices','purpose']}
    c.execute('UPDATE conversations SET last_seen=? WHERE channel=? AND peer=?',(time.time(),channel,peer))
    text=clean(event.get('text','')).strip()
    action=event.get('action','')
    media=event.get('media') or ''
    if customer and not master and customer['blocked']:
        # v2.5.4: cliente bloqueado pela equipe recebe um único aviso educado e depois é ignorado.
        key=f'blocked_notice:{customer["id"]}'
        if not setting(c,key):
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(key,str(time.time())))
            queue(c,channel,peer,'Olá! No momento o atendimento automático não está disponível para este contato. Se precisar, nossa equipe entrará em contato. Obrigado pela compreensão. 🙏')
        return None
    if master and not action and is_command(text):
        # Comando interno da equipe: responde só ao Master, nunca ao cliente.
        queue(c,channel,peer,run_command(c,text,'master'))
        return None
    master_resume=master and (text.casefold() in ['menu','/start','/menu','/master'] or action=='master_home')
    if conv['paused'] and master_resume:
        c.execute('UPDATE conversations SET paused=0 WHERE channel=? AND peer=?',(channel,peer))
        audit(c,'master','master_resume_self',channel+':'+peer)
    if conv['paused'] and not master_resume:
        content=text or (media_label(media) if media else ('[arquivo]' if event.get('attachment') else ''))
        if content:
            # Complementos ficam na solicitação existente, sem novos alertas por mensagem.
            ticket=c.execute('SELECT * FROM tickets WHERE channel=? AND peer=? AND status="open" ORDER BY id DESC LIMIT 1',(channel,peer)).fetchone()
            team_replied=bool(ticket and c.execute('SELECT 1 FROM support_messages WHERE ticket_id=? AND direction="outgoing" LIMIT 1',(ticket['id'],)).fetchone())
            if ticket and ticket['offline'] and not ticket['assumed'] and not team_replied and not master:
                # v2.5.4: fora do horário, tudo que o cliente manda vira recado do chamado.
                first=add_recado(c,ticket,content)
                if first:
                    state.pop('await',None)
                    c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
                    queue(c,channel,peer,sai.recado_confirmation(c,ticket['id']))
                    return None
            elif ticket:
                c.execute('UPDATE tickets SET summary=? WHERE id=?',((ticket['summary']+'\nCliente: '+content)[:4000],ticket['id']))
        return None
    if not action and text.casefold()=='/master':
        action='master_home'
    if not action and (text.casefold() in ['menu','/start','/menu'] or (not state.get('await') and text.casefold() in ['oi','olá','ola','iniciar'])):
        action='home'
    if not action and text.isdigit() and state.get('await') in (None,'','support_problem'):
        options=[o for o in state.get('options',[]) if not o[0].startswith('https://')]
        n=int(text)-1
        if 0<=n<len(options):
            action=options[n][0]
    if not action and state.get('await') in (None,'','support_problem'):
        for oid,label in state.get('options',[]):
            if text.casefold() in [label.casefold(),label[:24].casefold()]:
                action=oid
                break
    # Master também entra na IA ao tocar em Tirar dúvidas/Suporte: é assim
    # que o dono testa o atendimento. Comandos Master seguem tratados antes.
    ai_on=sai.enabled(c)
    if expired:
        action='home'
    result=None
    sent=False

    def menu_page(page):
        nonlocal sent
        data=state['menu_full']
        total=(len(data['options'])+6)//7
        page=max(0,min(page,total-1))
        opts=data['options'][page*7:(page+1)*7]
        if page:opts=opts+[['menu_page:'+str(page-1),'⬅️ Opções anteriores']]
        if page+1<total:opts=opts+[['menu_page:'+str(page+1),'➡️ Mais opções']]
        state['options']=opts
        queue(c,channel,peer,data['message']+f'\n\n📋 Página {page+1}/{total}',opts,kind='navigation')
        sent=True

    def send(message,options=None,contact=False,key=None,extra=None,kind=None):
        nonlocal sent
        sent=True
        if key:
            from .studio import apply as studio_apply
            message,options=studio_apply(c,key,message,options,{'customer':customer,'channel':channel,'master':master,'name':re.sub(r'\s+',' ',str(event.get('name') or (customer['name'] if customer else '') or 'Cliente')).strip()[:60],'extra':extra})
        state.pop('menu_full',None)
        if len(options or [])>10:
            state['menu_full']={'message':message,'options':options}
            menu_page(0)
            return
        state['options']=options or []
        queue(c,channel,peer,message,options,contact,kind=kind or ('navigation' if options else 'message'))

    def identified(pending,require_phone=False):
        if master or (customer and (not require_phone or customer['phone'])):
            return True
        state['pending']=pending
        if channel=='telegram':
            send('🔐 Para liberar seu teste gratuito, precisamos verificar seu telefone uma única vez. O Telegram não compartilha esse dado automaticamente.',[PLANS_BACK,BACK],True)
        else:
            send('🔐 Para liberar um teste gratuito, precisamos confirmar seu número. Solicite a vinculação à equipe.',[['support:human','🛠️ Suporte'],BACK])
        return False

    def eligible():
        return master or customer and not customer['ever_client'] and not c.execute('SELECT 1 FROM trials WHERE customer_id=? AND status!="not_generated"',(customer['id'],)).fetchone()

    def master_menu():
        state.clear()
        send('👑 Área Master\nSeu contato foi reconhecido. Validações sem limite de quantidade neste sistema, com histórico separado dos clientes. Cada clique de geração chama o fornecedor real.',[['trial_start','🎁 Validar fluxo de teste'],['master_catalog','⚡ Validar modalidade'],['master_history','📋 Minhas validações'],['master_status','📊 Diagnóstico'],BACK])

    def reserve_master(kind):
        nonlocal result
        if not master or kind not in available_trials(c,include_disabled=master):
            send('Esta modalidade está indisponível ou seu contato não possui permissão Master.',[BACK])
            return
        pending=c.execute('SELECT id FROM master_trials WHERE channel=? AND peer=? AND status IN ("reserved","requesting") ORDER BY id DESC LIMIT 1',(channel,peer)).fetchone()
        if pending:
            send('⏳ Sua validação #'+str(pending['id'])+' está em processamento. Aguarde a resposta antes de iniciar outra.',[['master_history','📋 Minhas validações'],['master_home','👑 Área Master'],BACK])
            return
        context={k:state.get(k,'') for k in ['trial_device','brand','platform','app_name','trial_app_id']}
        tid=c.execute('INSERT INTO master_trials(channel,peer,verified_phone,kind,status,context,created) VALUES(?,?,?,?,"reserved",?,?)',(channel,peer,event.get('verified_phone') or '',kind,json.dumps(context,ensure_ascii=False),time.time())).lastrowid
        result={'master_trial':True,'trial_id':tid,'channel':channel,'peer':peer}
        state['pending_master_trial_id']=tid
        send('👑 Validação Master #'+str(tid)+' em preparação. Aguarde; não clique novamente. Ela não utiliza a cota de teste dos clientes.')
        audit(c,'master','master_trial_reserved',tid)

    def trial_unavailable():
        if customer and customer['ever_client']:
            message='🔒 O teste gratuito é exclusivo para novos clientes. Seu cadastro já é ou já foi cliente.'
            opts=[['renew','🔄 Renovar acesso'],PLANS_BACK]
        else:
            t=c.execute('SELECT * FROM trials WHERE customer_id=?',(customer['id'],)).fetchone() if customer else None
            message=trial_status_message(t)
            opts=[['trial_status','🔎 Ver situação da solicitação'],['trial_review','👤 Solicitar conferência'],PLANS_BACK]
        send(message,opts+[BACK])

    def get_plan():
        return c.execute('SELECT * FROM plans WHERE id=? AND active=1 AND price>0 AND tier!=""',(state.get('plan_id',-1),)).fetchone()

    def summary(p):
        return f'📺 Plano {p["tier"]}\n📱 Dispositivos: {p["devices"]}\n📅 Validade: {PERIODS.get(p["days"],str(p["days"])+" dias")}\n💰 Valor: {money(p["price"])}'

    def show_summary():
        p=get_plan()
        if not p:
            send('Escolha um plano disponível para continuar.',[PLANS_BACK,BACK])
            return
        opts=[['contract','💳 Contratar agora']]
        if state.get('purpose')=='renewal':
            reason='🔄 Renovação mantém seu acesso e não libera outro teste.'
        elif eligible():
            if available_trials(c,include_disabled=master):
                opts.append(['trial','🎁 Experimentar o serviço'])
                reason='🎁 Antes de pagar, você pode experimentar uma modalidade disponível. Um único teste por novo cliente, com telefone verificado.'
            else:
                reason='💬 Para experimentar antes de contratar, consulte nossa equipe.'
                opts.append(['support:human','👤 Consultar teste'])
        elif customer and customer['ever_client']:
            reason='🔒 Seu cadastro já é ou já foi cliente. O teste é exclusivo para novos clientes que nunca testaram.'
        else:
            t=c.execute('SELECT status FROM trials WHERE customer_id=?',(customer['id'],)).fetchone() if customer else None
            reason=trial_status_message(t)
            opts.extend([['trial_status','🔎 Ver situação da solicitação'],['trial_review','👤 Solicitar conferência']])
        send(summary(p)+'\n\n'+reason+'\n\nComo deseja continuar?',opts+[PLANS_BACK,BACK])

    def trial_kinds():
        available=available_trials(c,include_disabled=master)
        kinds=[k for k in device_trials(state.get('trial_device')) if k in available]
        aid=state.get('trial_app_id')
        app=c.execute('SELECT trial_kinds FROM apps WHERE id=? AND active=1',(aid,)).fetchone() if aid else None
        if app and app['trial_kinds']:
            allowed=app['trial_kinds'].split(',')
            kinds=[k for k in kinds if k in allowed]
        return kinds

    def trial_context_ready():
        device=state.get('trial_device')
        aid=state.get('trial_app_id')
        if aid:
            a=c.execute('SELECT * FROM apps WHERE id=? AND active=1',(aid,)).fetchone()
            if not a or a['license_type']=='paid' or not app_matches(a,device,state.get('brand',''),state.get('platform','')):
                return False
        return bool(state.get('trial_started') and state.get('app_name') and
                    ((device=='tv' and state.get('brand') in BRANDS) or
                     (device in PLATFORMS and state.get('platform') in dict(PLATFORMS[device]))))

    def trial_menu(page=0):
        kinds=trial_kinds()
        if not trial_context_ready():
            send('Prepare seu dispositivo e aplicativo antes de escolher o teste.',[['trial','📱 Escolher dispositivo'],BACK])
            return
        if not kinds:
            send('Não há modalidade configurada para este aplicativo no momento. Nossa equipe pode orientar você.',[['support:human','👤 Solicitar atendimento'],['install_app','↩️ Aplicativos'],BACK])
            return
        page=max(0,min(page,(len(kinds)-1)//6))
        state['trial_page']=page
        opts=[['test:'+k,CLIENT_TRIALS[k][0]] for k in kinds[page*6:(page+1)*6]]
        if page:opts.append(['trial_modes:'+str(page-1),'⬅️ Opções anteriores'])
        if (page+1)*6<len(kinds):opts.append(['trial_modes:'+str(page+1),'➡️ Mais opções de teste'])
        opts.extend([['install_app','↩️ Aplicativos'],BACK])
        adult_note='\n🔞 Com adultos: ao escolher, você declara ter 18 anos ou mais.' if 'adult' in kinds else ''
        send('🎁 Escolha seu teste · '+str(page+1)+'/'+str((len(kinds)+5)//6)+'\n\nSelecione a modalidade indicada para seu aplicativo. Confira a duração indicada na opção e o vencimento nos dados de acesso.'+adult_note+'\n🔒 Um único teste no total, mesmo mudando de modalidade ou dispositivo.',opts)

    def profile(next_action):
        state['profile_next']=next_action
        state.pop('profile_ready',None)
        if not customer:
            return identified('profile')
        if state.get('profile_edit_name') or not customer['name'] or customer['name']=='Cliente':
            state['await']='profile_name'
            send('👤 Qual é o seu nome?', [PLANS_BACK,BACK])
            return False
        if not customer['contact_phone']:
            if customer['phone']:
                c.execute('UPDATE customers SET contact_phone=phone WHERE id=?',(customer['id'],))
            else:
                state['await']='profile_phone'
                send('📱 Qual é o seu telefone de contato? Envie DDI, DDD e número, somente números. Este contato não substitui a verificação exigida para testes.',[PLANS_BACK,BACK])
                return False
        if not customer['email']:
            state['await']='profile_email'
            send('✉️ Qual é o seu e-mail de contato?', [PLANS_BACK,BACK])
            return False
        state.pop('await',None)
        target=''
        if next_action=='generate_trial':
            k=state.get('trial_kind')
            target='\n\n🎁 Teste: '+CLIENT_TRIALS[k][0]+'\n⏰ Duração: '+CLIENT_TRIALS[k][1]
        elif state.get('purpose')=='activation':
            a=c.execute('SELECT * FROM apps WHERE id=?',(state.get('activation_app',-1),)).fetchone()
            if a:target=f'\n\n📺 Ativação: {a["name"]}\n📅 Licença: {a["validity"]}\n💰 Valor: {money(a["price"])}'
            if state.get('activation_data'):target+='\n📋 Dados do app: '+decrypt(state['activation_data'])
        elif get_plan():
            target='\n\n'+summary(get_plan())
        contact=customer['contact_phone'] or customer['phone'] or 'A confirmar'
        send(f'📋 Confira seus dados:\n👤 {customer["name"]}\n📱 {contact}\n✉️ {customer["email"]}'+target,[['profile_confirm','✅ Confirmar dados'],['profile_edit','✏️ Corrigir dados'],PLANS_BACK,BACK])
        return False

    def client_area(step):
        """v2.5.4 · Área do Cliente no próprio chat. Identidade = número verificado do WhatsApp / ID do Telegram."""
        menu=[['ca_plan','📅 Meu plano e validade'],['ca_access','🔑 Reenviar meus acessos'],['renew','🔄 Renovar'],['ca_payments','🧾 Meus pagamentos'],['support','🛠️ Suporte'],BACK]
        if not customer or not customer['ever_client']:
            opts=([['trial_start','🎁 Experimentar']] if not customer or eligible() else [])+[['plans','💳 Planos e contratação'],faq('geral'),BACK]
            send('👤 Área do Cliente\n\nVocê ainda não tem plano ativo com a gente. 😊\nQue tal experimentar ou conhecer nossos planos?',opts)
            return
        v=validity(customer['expires'])
        situation='✅ Ativo' if v is True else '⚠️ Vencido' if v is False else '🔎 A confirmar'
        name=first_name()
        if step=='client_area':
            send(f'👤 Área do Cliente{" · "+name if name else ""}\n\n📦 Plano: {customer["plan"] or "A confirmar"} · {situation}\nEscolha uma opção:',menu)
        elif step=='ca_plan':
            left=''
            from .client_area import parse_expiry
            exp=parse_expiry(customer['expires'] or '')
            if exp and v:
                days=max(0,int((exp-time.time())//86400))
                left=f'\n⏳ Faltam {days} dia(s).' if days else '\n⏳ Vence hoje.'
            send(f'📅 Meu plano e validade\n\n📦 Plano: {customer["plan"] or "A confirmar"}\n📱 Dispositivos: {customer["devices"] or 1}\n📅 Vencimento: {customer["expires"] or "A confirmar"}\nSituação: {situation}{left}',
                 [['renew','🔄 Renovar'],['support','🛠️ Suporte'],['client_area','↩️ Área do Cliente'],BACK])
        elif step=='ca_access':
            data=decrypt(customer['access']) if customer['access'] else ''
            if v is False:
                send('⚠️ Seu plano está vencido. Renove para voltar a usar seus acessos.',[['renew','🔄 Renovar'],['support','🛠️ Suporte'],['client_area','↩️ Área do Cliente'],BACK])
            elif not data.strip():
                send('🔑 Não encontrei dados de acesso salvos no seu cadastro. Nossa equipe pode reenviar para você.',[['support','🛠️ Suporte'],['client_area','↩️ Área do Cliente'],BACK])
            else:
                audit(c,'bot','client_access_resent',customer['id'])
                send('🔑 Seus dados de acesso\n📅 Validade: '+(customer['expires'] or 'A confirmar')+'\n\n'+data[:3000]+'\n\n🔒 Não compartilhe esses dados.',[['access_help','📲 Como acessar'],['support','🛠️ Suporte'],['client_area','↩️ Área do Cliente'],BACK],kind='important')
        elif step=='ca_payments':
            statuses={'awaiting_payment':'⏳ Aguardando Pix','review':'🔎 Em conferência','paid':'✅ Pago','fulfilled':'✅ Entregue','cancelled':'❌ Cancelado'}
            rows=c.execute('SELECT id,amount,status,created FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT 5',(customer['id'],)).fetchall()
            lines=[f'#{o["id"]} · {datetime.fromtimestamp(o["created"] or 0,ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y")} · {money(o["amount"] or 0)} · {statuses.get(o["status"],o["status"])}' for o in rows]
            send('🧾 Meus pagamentos\n\n'+('\n'.join(lines) if lines else 'Nenhum pagamento encontrado no seu cadastro.'),[['support:payment','💳 Ajuda com pagamento'],['support','🛠️ Suporte'],['client_area','↩️ Área do Cliente'],BACK])
        else:
            send('👤 Área do Cliente\nEscolha uma opção:',menu)

    # Botões críticos antigos não podem mudar o ramo em andamento.
    guarded=action in ['understood','contract','trial','profile_confirm','profile_edit','profile_use_phone','app_ready','have_app','install_app','app_contract','android_app','payment','generate_trial'] or action.startswith(('test:','trialdevice:','brand:','platform:','trialapp:','trial_modes:','menu_page:','master_test:'))
    offered={o[0] for o in state.get('options',[])}
    if event.get('action') and not expired and guarded and action not in offered and (offered or action.startswith('master_test:') or (master and action.startswith('test:'))):
        cached_menu=state.get('menu_full')
        send('↩️ Essa opção pertence a uma etapa anterior. Continue pelas opções atuais abaixo.',state.get('options',[]))
        if cached_menu:state['menu_full']=cached_menu
        c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
        return None

    if action.startswith('menu_page:') and state.get('menu_full'):
        page=action.split(':',1)[1]
        menu_page(int(page) if page.isdigit() else 0)
        c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
        return None

    def humans(category,description,recado=None):
        state.pop('await',None)
        ai_summary=sai.transcript(state)
        history=list(state.get('ai_history') or [])
        if recado and not history:
            history=[{'role':'user','content':recado}]
        for key in ('ai_job','ai_history','ai_rounds','ai_category','human_direct','ai_attempts','human_requested','insist','support_path','faq_context','faq_tutorial_category'):
            state.pop(key,None)
        context=f'Plano: {state.get("tier", "não selecionado")}\nDispositivo: {state.get("trial_device", "não informado")}\nMarca: {state.get("brand", "não informada")}\nApp: {state.get("app_name", "não informado")}\n'+clean(description)
        tid=handoff(c,channel,peer,customer,category,context,ai_summary=ai_summary,history=history)
        ticket=c.execute('SELECT offline FROM tickets WHERE id=?',(tid,)).fetchone()
        if ticket and ticket['offline']:
            # v2.5.4: fora do horário a equipe está offline; o cliente deixa (ou já deixou) o recado.
            send(sai.handoff_reply(c,tid,state,recado=recado))
        else:
            send(f'✅ Solicitação #{tid} registrada. Nossa equipe continuará o atendimento nesta conversa.\n'+support_hours(c),key='humans',extra={'pedido':tid},kind='support')

    def first_name():
        name=re.sub(r'\s+',' ',str((customer['name'] if customer else '') or event.get('name') or '')).strip()
        return name.split(' ')[0][:30] if name and name!='Cliente' else ''

    def human_intro():
        """Pedido de atendente: o Shelby se apresenta e pede os detalhes antes de chamar a equipe (v2.5.4)."""
        emoji,greet=greeting_parts(datetime.now(ZoneInfo('America/Sao_Paulo')).hour)
        name=first_name()
        state['await']='human'
        state['human_requested']=True
        state['category']=state.get('category') or 'Atendimento'
        send(f'{emoji} {greet}{", "+name if name else ""}! Que bom ter você por aqui. 😊\n'
             'Eu sou o *Shelby*, assistente virtual da Shelby Systems. Vou me dedicar pessoalmente para resolver sua solicitação '
             '— e, se eu não conseguir, chamo na hora um dos nossos especialistas.\n\n'
             '✍️ Me conte com detalhes o que está acontecendo: aparelho, aplicativo e o que aparece na tela.\n'+support_hours(c),[BACK])

    def polite_insist():
        """Cliente insiste sem descrever o problema: educado, sem encaminhar ainda."""
        n=int(state.get('insist',0))+1
        state['insist']=n
        state['await']='human'
        state['human_requested']=True
        if ai_tried():
            msg=('Entendo, e quero muito resolver isso para você! 🙏 Antes de chamar um especialista, me ajude com mais um detalhe: '
                 'o que aconteceu quando você seguiu a orientação? (mensagem de erro, em qual etapa parou, aparelho e aplicativo)')
        elif n%2:
            msg=('Entendo perfeitamente, e vou garantir que você seja atendido por um especialista se for preciso. 🙂 '
                 'Para isso, preciso entender o que está acontecendo: pode me contar com detalhes? (aparelho, aplicativo e mensagem que aparece)')
        else:
            msg=('Fique tranquilo, estou aqui para ajudar! Assim que eu entender o problema, tento resolver na hora — e, se não der, '
                 'encaminho para nossa equipe com tudo explicado. O que está acontecendo?')
        send(msg+'\n'+support_hours(c),[BACK])

    def attempts():
        return int(state.get('ai_attempts',0))

    def ai_tried():
        return any(i.get('role')=='assistant' for i in state.get('ai_history') or [])

    def start_ai(question,category='Suporte após IA',fallback=None):
        """IA só dentro do caminho de Suporte: a pessoa tocou em Suporte/ajuda
        e descreveu, ou pediu atendente já dentro desse caminho. Texto livre
        no meio do listmenu nunca chama a IA (não atropela a navegação)."""
        nonlocal result
        if not ai_on or category in HUMAN_ONLY or not state.get('support_path'):
            humans(category,fallback or question,recado=text or None)
            return
        if sai.wants_human(question):
            if attempts()>=sai.min_attempts(c):
                # Só atende a insistência depois de a IA tentar de verdade (support_ai_min_attempts, padrão 2).
                sai.remember(state,'user',question)
                humans(category,'Cliente insistiu em falar com um atendente após a IA tentar ajudar.\nÚltima mensagem: '+question[:800])
                return
            if sai.pure_insistence(question):
                human_intro() if not state.get('human_requested') else polite_insist()
                return
        rounds=int(state.get('ai_rounds',0))
        if rounds>=sai.max_rounds(c):
            sai.remember(state,'user',question)
            humans(category,'Limite de rodadas da IA atingido.\nÚltima mensagem: '+question[:800])
            return
        first=rounds==0
        state['ai_rounds']=rounds+1
        state['await']='ai_pending'
        state['ai_job']=eid
        state['ai_category']=state.get('ai_category') or category
        sai.remember(state,'user',question)
        result={'support_ai':True,'channel':channel,'peer':peer,'job':eid,'question':question[:2000]}
        if first:
            send(sai.INTRO)

    if customer and phone and state.get('pending') and not action:
        action=state.pop('pending')
    if action:
        # A IA nunca atropela o fluxo: qualquer botão/listmenu cancela uma resposta
        # pendente. Só Suporte/Resolvido preservam o contexto para escalar/encerrar.
        state.pop('ai_job',None)
        if state.get('await')=='ai_pending':
            state.pop('await',None)
        if action not in ('support:human','ai_ok'):
            for key in ('ai_history','ai_rounds','ai_category','ai_attempts','human_requested','insist','support_path','faq_context','faq_tutorial_category'):
                state.pop(key,None)
    if action in ['home','products','services','tv_services','plans','renew','apps','support','about','client_area','client_shortcut','programming','development','web_design','automation','group_robots','pc_maintenance','other_service','modified_apps','ready_flows','courses_ebooks','ai_prompts','scripts'] or action.startswith('ca_'):
        state.pop('await',None)
        state.pop('pending',None)
    awaiting=state.get('await')
    if not action and awaiting in ['profile_name','profile_phone','profile_email']:
        if event.get('attachment') or not text:
            send('Nesta etapa, responda somente por texto.',[PLANS_BACK,BACK])
        elif awaiting=='profile_name' and 2<=len(text)<=100:
            c.execute('UPDATE customers SET name=? WHERE id=?',(text,customer['id']))
            state['profile_name_confirmed']=True
            state.pop('profile_edit_name',None)
            action='profile'
        elif awaiting=='profile_phone' and re.fullmatch(r'\d{10,15}',text):
            c.execute('UPDATE customers SET contact_phone=? WHERE id=?',(text,customer['id']))
            action='profile'
        elif awaiting=='profile_email' and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',text) and len(text)<=254:
            c.execute('UPDATE customers SET email=? WHERE id=?',(text,customer['id']))
            action='profile'
        else:
            send('Confira o formato e envie novamente. Nome: 2–100 caracteres; telefone: DDI + DDD + número; e-mail: nome@dominio.com.',[PLANS_BACK,BACK])
        if customer:
            customer=c.execute('SELECT * FROM customers WHERE id=?',(customer['id'],)).fetchone()
    elif action=='profile_use_phone' and customer:
        c.execute('UPDATE customers SET contact_phone=? WHERE id=?',(customer['phone'],customer['id']))
        customer=c.execute('SELECT * FROM customers WHERE id=?',(customer['id'],)).fetchone()
        action='profile'
    elif not action and awaiting=='activation_data':
        if event.get('attachment') or not 3<=len(text)<=1000:
            send('Envie os dados exigidos pelo aplicativo por texto (até 1.000 caracteres). Não envie senha da sua conta ou fotos.',[['apps','↩️ Aplicativos'],BACK])
        else:
            state['activation_data']=encrypt(text)
            state.pop('await',None)
            action='profile'
            state['profile_next']='payment'
    elif not action and awaiting=='app_name':
        if text:
            app=c.execute('SELECT * FROM apps WHERE active=1 AND lower(name)=lower(?)',(text,)).fetchone()
            if app:
                action=f'trialapp:{app["id"]}'
            else:
                state.pop('await',None)
                state['app_name']=text[:80]
                send(f'📲 {text[:80]} não está na lista de aplicativos gratuitos do TV Live.\n\nPara continuar o teste sem interrupção, escolha um aplicativo da lista. Se precisar de ajuda, toque em Suporte e descreva o aparelho.',[['install_app','↩️ Ver aplicativos gratuitos'],['apps','📺 App TV'],['support:human','🛠️ Suporte'],BACK])
    elif not action and awaiting=='human':
        if text:
            category=state.get('human_direct') or state.get('category','Atendimento')
            start_ai(text,category,text)
        else:
            send('Descreva sua dúvida por texto para encaminharmos ao atendente.',[BACK])
    elif not action and awaiting=='model':
        if text:
            state.pop('await',None)
            state['device_model']=text[:120]
            send('📺 Modelo registrado: '+text[:120]+'\n\nVolte à lista de aplicativos gratuitos para continuar o teste. Se nenhum aparecer na loja do aparelho, toque em Suporte e descreva o que aparece na tela.',[['install_app','↩️ Ver aplicativos gratuitos'],['support:human','🛠️ Suporte'],BACK])
        else:
            send('Informe o modelo e o sistema do aparelho por texto. Não é necessário enviar fotos ou áudios.',[BACK])
    elif not action and awaiting=='proof':
        order=c.execute('SELECT * FROM orders WHERE id=? AND customer_id=?',(state.get('order',-1),customer['id'] if customer else -1)).fetchone()
        if order and order['status'] in ['awaiting_payment','review'] and (text or event.get('attachment')):
            c.execute('UPDATE orders SET proof=?,status="review" WHERE id=?',(event.get('attachment') or text[:2000],order['id']))
            if order['status']!='review':
                notify(c,f'Comprovante recebido · pedido #{order["id"]}',f'{customer["name"]}\nTelefone: {customer["contact_phone"] or customer["phone"]}\nE-mail: {customer["email"]}\nValor: {money(order["amount"])}\nConfira o comprovante em Pedidos. Aguarda conferência; não é confirmação bancária.')
            state.pop('await',None)
            send('✅ Comprovante recebido. Seu pedido aguarda conferência do Pix. Avisaremos após confirmar o recebimento.',[BACK],key='proof_received',kind='important')
    elif not action and awaiting=='support_problem':
        if text:
            start_ai(text,state.get('ai_category') or 'Problema com acesso',text)
        else:
            send('Descreva o problema por texto, incluindo dispositivo e aplicativo. Não envie senhas.',[BACK])
    elif not action and awaiting:
        if awaiting=='ai_pending':
            send('Aguarde a orientação ou solicite um atendente.',[['support:human','🛠️ Suporte']])
    elif not action:
        # Texto livre fora do Suporte NÃO chama a IA: o menu responde do
        # jeito atual, sem interferência na navegação do listmenu.
        action='home'

    if customer and not master:
        _interests={'tv_services':'interesse:tv','plans':'interesse:tv','trial_start':'interesse:tv','trial':'interesse:tv',
        'apps':'interesse:produto:apps-tv','app':'interesse:produto:apps-tv',
        'modified_apps':'interesse:produto:apps-modificados','ready_flows':'interesse:produto:fluxos-prontos',
        'courses_ebooks':'interesse:produto:cursos-ebooks','ai_prompts':'interesse:produto:prompts-ia','scripts':'interesse:produto:scripts',
        'programming':'interesse:servico:programacao','development':'interesse:servico:desenvolvimento',
        'web_design':'interesse:servico:web-design','automation':'interesse:servico:automacoes','group_robots':'interesse:servico:robos-grupos',
        'pc_maintenance':'interesse:servico:manutencao-pc','other_service':'interesse:servico:outro'}
        _interest=_interests.get(action)
        if not _interest and action.startswith('app:'):
            _interest='interesse:produto:apps-tv'
        if not _interest and action.startswith('svc_'):
            _cat=action.split(':',1)[0].replace('svc_','')
            _interest={'programming':'interesse:servico:programacao','development':'interesse:servico:desenvolvimento','web_design':'interesse:servico:web-design','automation':'interesse:servico:automacoes','group_robots':'interesse:servico:robos-grupos','pc_maintenance':'interesse:servico:manutencao-pc','other_service':'interesse:servico:outro'}.get(_cat)
        if _interest:record_interest(c,customer['id'],_interest)
    if action=='home':
        welcome_key='welcome:'+channel+':'+peer
        if channel=='telegram' and (not setting(c,welcome_key) or expired):
            queue(c,channel,peer,'',media='welcome')
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(welcome_key,str(time.time())))
        state={k:v for k,v in state.items() if k in ['plan_id','tier','devices','purpose']}
        h=datetime.now(ZoneInfo('America/Sao_Paulo')).hour
        greeting_emoji,greeting=greeting_parts(h)
        display_name=re.sub(r'\s+',' ',str(event.get("name") or "Cliente")).strip()[:60]
        send(f'{greeting_emoji} {greeting}, {display_name}!\n🤖 Sou o Shelby, assistente virtual da Shelby Systems.\n{PITCH}\n\n'+('👑 Seu contato tem acesso Master.\n' if master else '')+'Como posso ajudar?',HOME+([['master_home','👑 Área Master']] if master else []),key='welcome')
    elif action=='products':
        send('🛍️ Produtos\nEscolha uma categoria:',PRODUCTS,key='products')
    elif action=='services':
        send('💼 Serviços\nEscolha o que você precisa:',SERVICES,key='services')
    elif action=='tv_services':
        send('📺 Serviços TV\nEscolha uma opção:',TV_SERVICES,key='tv_services')
    elif action=='client_shortcut':
        if customer and customer['ever_client']:
            client_area('client_area')
        else:
            send('🔒 Esta opção é exclusiva para clientes com cadastro ativo.\n\nSe você já contratou, use o mesmo contato da compra ou fale com a equipe.',[['plans','💳 Planos e contratação'],['support:human','🛠️ Suporte'],['tv_services','↩️ Serviços TV'],BACK])
    elif action.startswith('prodcat:'):
        category=action.split(':',1)[1]
        labels={'bases_apps':'📱 Bases de Apps','ready_flows':'🔄 Fluxos prontos','courses_ebooks':'🎓 Cursos e eBooks','ai_prompts':'🤖 Prompts para IA','scripts':'💻 Scripts'}
        if category not in labels:
            send('Categoria não encontrada.',[['products','↩️ Produtos'],BACK])
        else:
            items=c.execute('SELECT id,name,price,product_type FROM products WHERE category=? AND active=1 ORDER BY name,id',(category,)).fetchall()
            options=[[f'prod:{p["id"]}',f'{p["name"]} · '+('Gratuito' if p['product_type']=='free' else money(p['price']))] for p in items]
            if options:
                send(labels[category]+'\nEscolha um item para ver os detalhes:',options+[['products','↩️ Produtos'],BACK])
            else:
                send(labels[category]+'\n\nAinda não há itens publicados nesta categoria. Nosso catálogo será atualizado em breve.',[faq('products'),['products','↩️ Produtos'],BACK])
    elif action.startswith('prod:'):
        product_id=action.split(':',1)[1]
        p=c.execute('SELECT * FROM products WHERE id=? AND active=1',(product_id,)).fetchone()
        if not p:
            send('Este produto não está disponível no momento.',[['products','↩️ Produtos'],BACK])
        else:
            state.clear()
            state.update(product_id=p['id'],product_category=p['category'])
            price='Gratuito' if p['product_type']=='free' else money(p['price'])
            msg=f'📦 {p["name"]}\n\n{p["description"] or "Consulte os detalhes com nossa equipe."}\n\n💳 Valor: {price}'
            if p['image_url']: msg+='\n🖼️ '+p['image_url']
            if p['product_type']=='paid' and p['link_url']: msg+='\n🔗 Link para compra: '+p['link_url']
            if p['product_type']=='free' and p['delivery_mode']=='automatic' and p['delivery_content']:
                msg+='\n\n'+decrypt(p['delivery_content'])
                if p['link_url']: msg+='\n'+p['link_url']
                send(msg,[['prodcat:'+p['category'],'↩️ Voltar ao catálogo'],['products','🛍️ Produtos'],BACK])
            elif p['product_type']=='free' and p['link_url']:
                msg+='\n\nAcesse pelo link: '+p['link_url']
                send(msg,[['prodcat:'+p['category'],'↩️ Voltar ao catálogo'],['products','🛍️ Produtos'],BACK])
            elif p['product_type']=='paid' and p['delivery_mode']=='automatic' and (p['delivery_content'] or p['link_url']):
                send(msg,[['prod_buy:'+str(p['id']),'💳 Comprar com Pix'],['prodcat:'+p['category'],'↩️ Voltar ao catálogo'],BACK])
            else:
                send(msg,[['prod_interest:'+str(p['id']),'🙋 Tenho interesse'],['prodcat:'+p['category'],'↩️ Voltar ao catálogo'],BACK])
    elif action.startswith('prod_buy:'):
        product_id=action.split(':',1)[1]
        p=c.execute('SELECT * FROM products WHERE id=? AND active=1 AND product_type="paid"',(product_id,)).fetchone()
        if not p:
            send('Este produto não está disponível para compra.',[['products','↩️ Produtos'],BACK])
        elif not customer:
            send('Não foi possível identificar seu cadastro. Solicite atendimento para continuar.',[['support:human','👤 Solicitar atendimento'],BACK])
        elif p['price']<=0:
            send('O preço deste produto ainda não foi configurado. Nossa equipe pode ajudar.',[['support:human','👤 Solicitar atendimento'],BACK])
        elif not automatic_enabled(c):
            send('O pagamento automático ainda não está configurado. Nossa equipe pode concluir seu pedido com segurança.',[['prod_interest:'+str(p['id']),'🙋 Solicitar atendimento'],BACK])
        else:
            current=c.execute('SELECT * FROM orders WHERE customer_id=? AND product_id=? AND status="awaiting_payment" AND amount=? ORDER BY id DESC LIMIT 1',(customer['id'],p['id'],p['price'])).fetchone()
            if current:
                order_id=current['id']
            else:
                order_id=c.execute('INSERT INTO orders(customer_id,channel,peer,plan_id,app_id,product_id,purpose,amount,created) VALUES(?,?,?,NULL,NULL,?,"digital_product",?,?)',(customer['id'],channel,peer,p['id'],p['price'],time.time())).lastrowid
            order=c.execute('SELECT * FROM orders WHERE id=?',(order_id,)).fetchone()
            try:
                charge=charge_for_order(c,order,customer,'Shelby Systems · '+p['name'])
                link=public_link(charge)
                send(f'💳 Pedido #{order_id} · {p["name"]}\n\n💰 Total: {money(p["price"])}\n\nPague pelo QR Code ou Pix copia e cola nesta página. A entrega será liberada automaticamente somente após a confirmação do provedor.\n\n🔗 Página segura de pagamento: {link}\n⏳ Validade: {expiration_minutes(c)} minutos.',[['products','🛍️ Produtos'],BACK],kind='important')
                send(charge['copy_paste'],[['products','🛍️ Produtos'],BACK])
            except Exception as exc:
                c.execute('UPDATE orders SET status="cancelled" WHERE id=?',(order_id,))
                notify(c,f'Falha ao gerar Pix · produto pedido #{order_id}',str(exc)[:200])
                send('Não conseguimos gerar o Pix agora. Seu pedido não foi cobrado. Nossa equipe foi avisada para ajudar.',[['prod_interest:'+str(p['id']),'🙋 Falar com a equipe'],BACK])
    elif action.startswith('prod_interest:'):
        product_id=action.split(':',1)[1]
        p=c.execute('SELECT id,name,category FROM products WHERE id=? AND active=1',(product_id,)).fetchone()
        if p:
            interest={'bases_apps':'interesse:produto:bases-apps','ready_flows':'interesse:produto:fluxos-prontos','courses_ebooks':'interesse:produto:cursos-ebooks','ai_prompts':'interesse:produto:prompts-ia','scripts':'interesse:produto:scripts'}.get(p['category'])
            if customer and interest: record_interest(c,customer['id'],interest)
            state['await']='human'
            state['support_path']=True
            state['category']='Interesse em produto digital'
            state['ai_category']='Interesse em produto digital · '+p['name']
            state['product_interest']=p['id']
            send('🙋 Interesse registrado em '+p['name']+'.\n\nEnvie sua dúvida ou diga que deseja adquirir este produto. Nossa equipe dará continuidade ao atendimento.',[BACK])
        else:
            send('Este produto não está disponível no momento.',[['products','↩️ Produtos'],BACK])
    elif action in ['programming','development','web_design','automation','group_robots','pc_maintenance','other_service']:
        send(f'{SERVICE_LABELS[action]}\n\nEscolha o tipo de serviço que você procura:',SERVICE_MENUS[action],key='services')
    elif action in SERVICE_ITEMS:
        label=SERVICE_ITEMS[action]
        detail=SERVICE_DETAILS[action]
        category=action.split(':',1)[0].replace('svc_','')
        # Escolher no listmenu não chama a IA. Ela só entra se a pessoa tocar em
        # Suporte e descrever a necessidade por texto.
        state['category']=f'Solicitação de serviço · {SERVICE_LABELS[category]}'
        if category=='group_robots':
            send(f'{label}\n\n{detail}\n\nPara pedir o orçamento, toque em ❓ Tirar dúvidas e envie o formulário:\n1) Canal (WhatsApp ou Telegram)\n2) Quantidade de grupos ou canais\n3) O que o robô precisa fazer no seu grupo\n\nA equipe responde com o valor mensal e os próximos passos.',[faq(action),['automation','↩️ Bots e automações'],BACK])
        elif category=='pc_maintenance':
            send(f'{label}\n\n{detail}\n\nPara pedir o orçamento, toque em ❓ Tirar dúvidas e envie o formulário:\n1) Marca e modelo do aparelho\n2) Qual é o problema\n3) Sua cidade e se prefere atendimento remoto ou presencial\n\nA equipe responde com o orçamento e os próximos passos.',[faq(action),['pc_maintenance','↩️ Assistência Técnica'],BACK])
        else:
            send(f'{label}\n\n{detail}\n\nPara solicitar ou tirar dúvidas, toque em ❓ Tirar dúvidas e conte o que você precisa, o prazo e a faixa de investimento, se já souber.',[faq(action),['services','↩️ Serviços'],BACK])
    elif action=='master_home':
        if master:master_menu()
        else:send('🔒 Esta área é exclusiva para contatos Master cadastrados no painel.',[BACK])
    elif action=='master_catalog' or action.startswith('master_catalog:'):
        if not master:
            send('🔒 Esta área é exclusiva para contatos Master cadastrados no painel.',[BACK])
        else:
            kinds=available_trials(c,include_disabled=master)
            page_text=action.split(':',1)[1] if ':' in action else '0'
            page=max(0,min(int(page_text) if page_text.isdigit() else 0,max(0,(len(kinds)-1)//6)))
            opts=[['master_test:'+k,CLIENT_TRIALS[k][0]] for k in kinds[page*6:(page+1)*6]]
            if page:opts.append(['master_catalog:'+str(page-1),'⬅️ Anteriores'])
            if (page+1)*6<len(kinds):opts.append(['master_catalog:'+str(page+1),'➡️ Mais modalidades'])
            send('👑 Validação Master\nSelecione a modalidade. A geração é real, usa o link cadastrado e pode consumir recursos do fornecedor.' if kinds else 'Nenhuma modalidade habilitada/configurada.',opts+[['master_home','↩️ Área Master'],BACK])
    elif action.startswith('master_test:'):
        reserve_master(action.split(':',1)[1])
    elif action=='master_history':
        if not master:
            send('🔒 Esta área é exclusiva para contatos Master cadastrados no painel.',[BACK])
        else:
            runs=c.execute('SELECT id,kind,status,created FROM master_trials WHERE channel=? AND peer=? ORDER BY id DESC LIMIT 10',(channel,peer)).fetchall()
            names={'reserved':'Aguardando processamento','requesting':'Em processamento','generated':'Acesso recebido','review':'Sem confirmação','not_generated':'Não enviado','cancelled':'Cancelado'}
            lines=[f'#{r["id"]} · {CLIENT_TRIALS.get(r["kind"],(r["kind"],))[0]} · {names.get(r["status"],r["status"])}' for r in runs]
            send('👑 Minhas últimas validações\n\n'+('\n'.join(lines) or 'Nenhuma validação registrada.'),[['master_catalog','⚡ Validar modalidade'],['master_home','↩️ Área Master'],BACK])
    elif action=='master_status':
        if not master:
            send('🔒 Esta área é exclusiva para contatos Master cadastrados no painel.',[BACK])
        else:
            rows=c.execute('SELECT channel,status,updated FROM connections').fetchall()
            info='\n'.join(('📱 WhatsApp' if r['channel']=='whatsapp' else '✈️ Telegram')+': '+(r['status'] if time.time()-r['updated']<90 else 'sem atualização recente') for r in rows)
            send('👑 Diagnóstico\n\n'+(info or 'Nenhuma conexão registrada.')+'\n🎁 Modalidades disponíveis: '+str(len(available_trials(c,include_disabled=master)))+'\n🔒 Segredos e links internos permanecem no painel.',[['master_home','↩️ Área Master'],BACK])
    elif action=='about':
        send('✨ Conheça a Shelby Systems\n\nTrabalhamos com serviço online para TV, reunindo entretenimento em um único app.\n\n📺 O que assistir\nCanais ao vivo, esportes, filmes, séries, conteúdo infantil, documentários e muito mais.\n\n📱 Onde usar\nSmart TV, TV Box, celular, tablet e computador, conforme a compatibilidade do aplicativo.\n\n🤝 Suporte ao cliente\nTemos um grupo de suporte exclusivo para clientes.\n🕘 Equipe humana: '+hours.summary(c)+' (Brasília). Fora do horário, deixe seu recado que retornamos.',[BACK],key='about')
    elif action=='plans':
        state.clear()
        state['purpose']='purchase'
        send('💳 Planos e contratação\nEscolha seu plano:',[['tier:Start','🌟 Start · 1 dispositivo'],['tier:Premium','💎 Premium · 1 a 2 dispositivos'],['tier:Family','👨‍👩‍👧‍👦 Family · 3 a 4 dispositivos'],faq('plans'),BACK],key='plans')
    elif action.startswith('tier:'):
        tier=action.split(':',1)[1]
        if tier in ['Start','Premium','Family']:
            state['tier']=tier
            state['purpose']='purchase'
            if tier=='Start':
                state['devices']=1
                action='periods'
            else:
                choices=[1,2] if tier=='Premium' else [3,4]
                send(f'📺 Plano {tier}\nEscolha a quantidade de dispositivos:',[[f'count:{n}',f'📱 {n} dispositivo(s)'] for n in choices]+[PLANS_BACK,BACK])
    if action.startswith('count:') and state.get('tier') in ['Premium','Family']:
        n=action.split(':')[1]
        allowed=['1','2'] if state['tier']=='Premium' else ['3','4']
        if n in allowed:
            state['devices']=int(n)
            action='periods'
    if action=='periods':
        send(f'📺 Plano {state.get("tier","Start")}\n📱 {state.get("devices",1)} dispositivo(s)\nEscolha o período desejado:',[[f'period:{d}',f'📅 {label}'] for d,label in PERIODS.items()]+[PLANS_BACK,BACK])
    elif action.startswith('period:') and state.get('tier'):
        days=action.split(':')[1]
        p=c.execute('SELECT * FROM plans WHERE tier=? AND devices=? AND days=? AND active=1 AND price>0',(state['tier'],state.get('devices',1),days)).fetchone()
        if p:
            for key in ['profile_next','profile_ready','trial_kind','activation_app','activation_data','order','trial_device','brand','platform','app_name','trial_app_id']:
                state.pop(key,None)
            state['plan_id']=p['id']
            show_summary()
        else:
            send('O valor desta opção está sendo atualizado. Solicite uma cotação à equipe.',[['support:human','👤 Solicitar atendimento'],['periods','↩️ Voltar aos períodos'],BACK])
    elif action=='understood':
        # Compatibilidade com mensagens anteriores; não é mais um botão do fluxo novo.
        show_summary()
    elif action=='contract' and get_plan():
        profile('payment')
    elif action=='profile':
        if state.get('profile_next') in ['payment','generate_trial']:
            profile(state['profile_next'])
        else:
            send('Escolha se deseja testar ou contratar antes de informar os dados.',[PLANS_BACK,BACK])
    elif action=='profile_edit' and customer:
        state['profile_edit_name']=True
        c.execute('UPDATE customers SET email="",contact_phone="" WHERE id=?',(customer['id'],))
        customer=c.execute('SELECT * FROM customers WHERE id=?',(customer['id'],)).fetchone()
        profile(state['profile_next']) if state.get('profile_next') in ['payment','generate_trial'] else send('Selecione novamente seu pedido.',[PLANS_BACK,BACK])
    elif action=='profile_confirm' and customer and customer['email'] and (customer['contact_phone'] or channel in ('telegram','whatsapp')):
        state.pop('await',None)
        if state.get('profile_next') not in ['payment','generate_trial']:
            send('Escolha se deseja testar ou contratar antes de confirmar o cadastro.',[PLANS_BACK,BACK])
            action=''
        else:
            state['profile_ready']=True
            action=state['profile_next']
    if action=='payment':
        p=get_plan()
        app=c.execute('SELECT * FROM apps WHERE id=? AND active=1',(state.get('activation_app',-1),)).fetchone() if state.get('purpose')=='activation' else None
        if not customer or not state.get('profile_ready'):
            profile('payment')
        elif (state.get('purpose')=='activation' and not app) or (state.get('purpose')!='activation' and not p):
            send('Selecione novamente o plano ou aplicativo.',[PLANS_BACK,['apps','📺 Ativação de Apps Smart'],BACK])
        elif not automatic_enabled(c) and (not setting(c,'pix_key') or not setting(c,'pix_name')):
            send('O pagamento está sendo configurado. Nossa equipe pode ajudar.',[['support:human','👤 Solicitar atendimento'],BACK])
        else:
            plan_id=None if app else p['id']
            app_id=app['id'] if app else None
            amount=app['price'] if app else p['price']
            current=c.execute('SELECT * FROM orders WHERE id=? AND customer_id=? AND status IN ("awaiting_payment","review")',(state.get('order',-1),customer['id'])).fetchone()
            if not current or current['plan_id']!=plan_id or current['app_id']!=app_id or current['amount']!=amount or (app and current['activation_data']!=state.get('activation_data','')):
                state['order']=c.execute('INSERT INTO orders(customer_id,channel,peer,plan_id,app_id,purpose,amount,created,activation_data) VALUES(?,?,?,?,?,?,?,?,?)',(customer['id'],channel,peer,plan_id,app_id,state.get('purpose','purchase'),amount,time.time(),state.get('activation_data','') if app else '')).lastrowid
            details=f'📲 Ativação: {app["name"]}\n📅 Licença: {app["validity"]}\n{app["instructions"]}' if app else summary(p)
            charge=None
            if automatic_enabled(c):
                order_row=c.execute('SELECT * FROM orders WHERE id=?',(state['order'],)).fetchone()
                try:
                    charge=charge_for_order(c,order_row,customer,f'Shelby Systems pedido {state["order"]}')
                except Exception as exc:
                    notify(c,f'Falha ao gerar Pix automático · pedido #{state["order"]}',f'{str(exc)[:200]}\nO cliente recebeu a chave Pix manual, se configurada.')
            if charge:
                link=public_link(charge)
                send(f'💳 Pagamento via Pix · Pedido #{state["order"]}\n\n{details}\n💰 Total: {money(amount)}\n\n⚡ Confirmação automática: assim que o banco aprovar, você recebe a confirmação aqui.\n⏳ Código válido por {expiration_minutes(c)} minutos.'+(f'\n📷 QR Code: {link}' if link else '')+'\n\nCopie o código Pix da próxima mensagem e cole em Pix Copia e Cola no app do banco.',[],kind='important')
                send(charge['copy_paste'],[['checkpay','✅ Já paguei'],PLANS_BACK,BACK])
            elif not setting(c,'pix_key') or not setting(c,'pix_name'):
                send('Não conseguimos gerar o Pix agora. Nossa equipe foi avisada e pode ajudar.',[['support:human','👤 Solicitar atendimento'],BACK])
            else:
              send(f'💳 Pagamento via Pix · Pedido #{state["order"]}\n\n{details}\n💰 Total: {money(amount)}\n\n🔑 Chave Pix: {setting(c,"pix_key")}\n👤 Favorecido: {setting(c,"pix_name")}\n🏦 Instituição: {setting(c,"pix_bank") or "Confira no aplicativo do banco"}\n\nConfira o favorecido antes de pagar. Após pagar, toque em Enviar comprovante. A ativação depende da conferência do recebimento pela equipe.',[['proof','📎 Enviar comprovante'],PLANS_BACK,BACK],key='payment_manual',extra={'pedido':state['order'],'detalhes':details,'valor':money(amount),'chave_pix':setting(c,'pix_key'),'favorecido':setting(c,'pix_name'),'instituicao':setting(c,'pix_bank') or 'Confira no aplicativo do banco'},kind='important')
    elif action=='checkpay' and customer and state.get('order'):
        charge=c.execute('SELECT p.* FROM pix_charges p JOIN orders o ON o.id=p.order_id WHERE p.order_id=? AND o.customer_id=? ORDER BY p.id DESC LIMIT 1',(state['order'],customer['id'])).fetchone()
        order_row=c.execute('SELECT status FROM orders WHERE id=?',(state['order'],)).fetchone()
        if order_row and order_row['status'] in ('paid','fulfilled'):
            send('✅ Seu pagamento já está confirmado. A equipe está preparando seu acesso.',[['support','🛠️ Suporte'],BACK])
        elif not charge:
            send('Não encontramos uma cobrança automática para este pedido. Se pagou pela chave, envie o comprovante.',[['proof','📎 Enviar comprovante'],BACK])
        else:
            c.execute('UPDATE pix_charges SET last_check=0 WHERE id=?',(charge['id'],))
            send('🔎 Estamos verificando com o banco. Assim que o Pix for identificado, a confirmação chega aqui automaticamente (normalmente em menos de 1 minuto).\n\nSe já passou de 10 minutos, você pode enviar o comprovante.',[['proof','📎 Enviar comprovante'],['support:payment','💳 Ajuda com pagamento'],BACK])
    elif action=='proof' and customer and state.get('order'):
        state['await']='proof'
        send('Envie o comprovante como imagem ou PDF de até 5 MB. A confirmação do pagamento será feita pela equipe.',[PLANS_BACK,BACK])
    elif action=='renew' and identified('renew'):
        if not customer['ever_client']:
            send('Não encontramos uma assinatura para renovar. Se você utilizou um teste, escolha um plano para contratar.',[['plans','💳 Contratar um plano'],['support:human','🛠️ Suporte'],BACK])
        else:
            v=validity(customer['expires'])
            status='Ativo' if v is True else 'Vencido' if v is False else 'A confirmar'
            send(f'📺 Seu acesso Shelby Systems\n📦 Plano: {customer["plan"] or "A confirmar"}\n📱 Dispositivos: {customer["devices"]}\n📅 Vencimento: {customer["expires"] or "A confirmar"}\nSituação: {status}',[['renew_current','🔄 Renovar meu plano'],['change_plan','🔀 Solicitar troca de plano'],['support:human','🛠️ Suporte'],BACK],key='renew',extra={'situacao':status,'dispositivos':customer['devices']})
    elif action=='change_plan':
        state['category']='Troca de plano'
        state['await']='human'
        send('Informe qual plano deseja e a quantidade de dispositivos. A equipe acompanhará sua troca. Não será liberado um novo teste.',[BACK])
    elif action=='renew_current' and identified('renew_current'):
        if customer['ever_client']:
            tier=customer['plan'] if customer['plan'] in ['Start','Premium','Family'] else ('Start' if customer['devices']==1 else 'Premium' if customer['devices']<=2 else 'Family')
            state.update(tier=tier,devices=customer['devices'],purpose='renewal')
            send(f'Renovar {tier} · {customer["devices"]} dispositivo(s)\nEscolha o período:',[[f'period:{d}',f'📅 {label}'] for d,label in PERIODS.items()]+[['renew','↩️ Voltar'],BACK])
    elif action in ['trial_start','trial']:
        if action=='trial_start':
            state.clear()
            state['purpose']='trial'
        if customer and not eligible():
            trial_unavailable()
        elif identified('trial',require_phone=True):
            if eligible() and state.get('purpose')!='renewal':
                state['trial_started']=True
                state.pop('trial_kind',None)
                state.pop('profile_ready',None)
                if available_trials(c,include_disabled=master):
                    tail=([['understood','↩️ Resumo do plano']] if get_plan() else [])+[faq('trial'),BACK]
                    send('🎁 Experimente a Shelby Systems\nEscolha seu dispositivo. A duração depende da modalidade. Um único teste gratuito por número.',[[f'trialdevice:{d}',label] for d,label in [('tv','📺 Smart TV'),('mobile','📱 Celular'),('box','📦 TV Box'),('computer','💻 Computador')]]+tail,key='trial_start')
                else:
                    send('Os testes automáticos estão indisponíveis no momento. Nenhum teste foi solicitado neste passo.',[['support:human','👤 Consultar disponibilidade'],BACK])
            else:
                trial_unavailable()
    elif action=='trial_status' and customer:
        t=c.execute('SELECT * FROM trials WHERE customer_id=?',(customer['id'],)).fetchone()
        if not t:
            send('🎁 Não há solicitação de teste no seu cadastro.',[['trial_start','🎁 Experimentar'],BACK])
        else:
            date=datetime.fromtimestamp(t['created'],ZoneInfo('America/Sao_Paulo')).strftime('%d/%m/%Y às %H:%M')
            opts=[['trial_review','👤 Solicitar conferência'],PLANS_BACK,BACK]
            if t['status']=='not_generated' and eligible():opts.insert(0,['trial_start','🎁 Experimentar'])
            send(f'📋 Solicitação #{t["id"]}\n📅 Registrada em: {date}\n\n'+trial_status_message(t),opts)
    elif action=='trial_review':
        humans('Conferência de teste','Cliente informa não ter recebido o acesso. Verificar a solicitação e a existência de acesso no fornecedor; não gerar novamente antes da conferência.')
    elif action.startswith('trialdevice:'):
        device=action.split(':')[1]
        if device in ['tv','mobile','box','computer']:
            for key in ['brand','platform','app_name','trial_app_id','trial_kind','profile_ready']:
                state.pop(key,None)
            state['trial_device']=device
            if device=='tv':
                send('📺 Qual é a marca da sua Smart TV?',[[f'brand:{b}','📺 '+b] for b in BRANDS]+[['trial','↩️ Dispositivos'],BACK])
            else:
                send('📱 Qual é o sistema do seu aparelho?',[[f'platform:{v}',label] for v,label in PLATFORMS[device]]+[['trial','↩️ Dispositivos'],BACK])
    elif action.startswith('platform:'):
        platform=action.split(':',1)[1]
        if platform in dict(PLATFORMS.get(state.get('trial_device'),[])):
            state['platform']=platform
            send('📲 Vamos preparar seu aparelho '+platform+'\nVocê já tem um aplicativo instalado?',[['have_app','✅ Já tenho aplicativo'],['install_app','📥 Preciso instalar'],['trialdevice:'+state['trial_device'],'↩️ Sistemas'],BACK])
    elif action.startswith('brand:') and action.split(':',1)[1] in BRANDS:
        state['brand']=action.split(':',1)[1]
        state.pop('app_name',None)
        state.pop('trial_app_id',None)
        send('📺 Vamos preparar sua TV '+state['brand']+'\nVocê já tem um aplicativo instalado?', [['have_app','✅ Já tenho aplicativo'],['install_app','📥 Preciso instalar'],['trialdevice:tv','↩️ Voltar às marcas'],BACK])
    elif action in ['have_app','install_app']:
        state['installing']=action=='install_app'
        # TV Live oferece somente aplicativos gratuitos/configurados para teste.
        apps=[a for a in c.execute('SELECT * FROM apps WHERE active=1 AND coalesce(license_type,"paid")!="paid" ORDER BY name') if app_matches(a,state.get('trial_device'),state.get('brand',''),state.get('platform',''))]
        opts=[[f'trialapp:{a["id"]}','📲 '+a['name']] for a in apps]
        if state.get('platform') in ['Android','Android TV','Fire TV']:
            opts.insert(0,['android_app','📲 Power Smarters V3'])
        if action=='have_app':
            opts.append(['other_app','📲 Outro aplicativo'])
            message='Qual aplicativo você usa? Selecione abaixo ou informe o nome em Outro aplicativo.'
        else:
            message='Abra a loja oficial do seu aparelho e pesquise uma das opções abaixo. Selecione o aplicativo para ver como instalar.'
            opts.extend([['no_store','🔎 Minha TV não tem Google Play']] if state.get('brand')=='TCL' else [])
            opts.append(['not_found','🔎 Não encontrei os aplicativos'])
        back=[f'brand:{state["brand"]}','↩️ Voltar'] if state.get('trial_device')=='tv' else [f'platform:{state.get("platform","")}','↩️ Voltar']
        send(message,opts+[['install_human','👤 Ajuda para instalar'],back,BACK])
    elif action=='other_app':
        state['await']='app_name'
        send('Digite o nome do aplicativo instalado. Não envie fotos ou áudios.',[BACK])
    elif action=='not_found':
        state['await']='model'
        send('Informe o modelo e o sistema do aparelho por texto. Nossa equipe indicará uma opção compatível.',[BACK])
    elif action in ['no_store','install_human']:
        where=state.get('brand') or state.get('platform') or state.get('trial_device') or 'meu aparelho'
        app_name=state.get('app_name') or 'o aplicativo indicado'
        state['category']='Ajuda para instalar'
        state['await']='human'
        state['support_path']=True
        from .tutorials import append_tutorial
        send(append_tutorial(c,f'📲 Ajuda para instalar {app_name} em {where}.\n\nDescreva por texto o que aparece na tela e em qual passo você parou. Aí eu tento resolver na hora, sem interromper seu teste.',text='instalar aplicativo',device=where,app=app_name,topic='instalar'),[BACK])
    elif action=='android_app' or action.startswith('trialapp:'):
        a=None if action=='android_app' else c.execute('SELECT * FROM apps WHERE id=? AND active=1',(action.split(':')[1],)).fetchone()
        builtin=(action=='android_app' and state.get('platform') in ['Android','Android TV','Fire TV'])
        if (a and a['license_type']!='paid' and app_matches(a,state.get('trial_device'),state.get('brand',''),state.get('platform',''))) or builtin:
            state['app_name']=a['name'] if a else 'Power Smarters V3'
            state['trial_app_id']=a['id'] if a else None
            state.pop('await',None)
            url=a['store_url'] if a else ('https://play.google.com/store/apps/details?id=com.artv.powerv3' if state.get('platform')!='Fire TV' else '')
            message=f'📲 {state["app_name"]}\n'
            if state.get('installing'):
                message+='Abra a loja oficial do aparelho, pesquise o nome acima, confira o desenvolvedor e a compatibilidade, selecione Instalar e abra o aplicativo. Se não encontrar, solicite ajuda.\n'
            if a:
                message+=a['instructions']+'\n'
            else:
                message+='Para aparelhos Android compatíveis. Após receber os dados, siga a orientação de login enviada. No Fire TV, confirme a disponibilidade na loja do aparelho.\n'
            message+='\nA duração do teste será indicada na modalidade escolhida e nos dados de acesso. A avaliação/licença do aplicativo é independente da assinatura Shelby Systems.'
            opts=[]
            if url:
                opts.append([url,'🛍 Abrir na loja'])
            opts.extend([['app_ready','✅ Instalei, escolher teste' if state.get('installing') else '✅ Escolher teste'],['install_human','👤 Preciso de ajuda para instalar'],['install_app','↩️ Voltar aos aplicativos'],BACK])
            send(message,opts)
        else:
            state.pop('await',None)
            send('📲 Esse aplicativo não participa do TV Live gratuito.\n\nAplicativos pagos ficam em 🛍️ Produtos → 📺 App TV, onde você pode consultar a ativação e a licença.',[['apps','🛍️ Ver App TV'],['install_app','↩️ Aplicativos gratuitos'],BACK])
    elif action=='app_ready':
        trial_menu()
    elif action.startswith('trial_modes:'):
        page=action.split(':',1)[1]
        trial_menu(int(page) if page.isdigit() else 0)
    elif action.startswith('test:'):
        kind=action.split(':',1)[1]
        if kind not in trial_kinds() or not trial_context_ready():
            send('Esta modalidade não está disponível neste caminho. Selecione novamente seu aplicativo.',[['install_app','📲 Aplicativos'],PLANS_BACK,BACK])
        elif identified(action,require_phone=True):
            if not eligible() or state.get('purpose')=='renewal':
                trial_unavailable()
            elif master:
                reserve_master(kind)
            else:
                state['trial_kind']=kind
                profile('generate_trial')
    elif action=='generate_trial':
        kind=state.get('trial_kind')
        if not master and customer and customer['phone'] and eligible() and state.get('purpose')!='renewal' and state.get('profile_ready') and trial_context_ready() and kind in trial_kinds():
            context={k:state.get(k,'') for k in ['trial_device','brand','platform','app_name','trial_app_id']}
            previous=c.execute('SELECT * FROM trials WHERE customer_id=?',(customer['id'],)).fetchone()
            if previous:
                # Reutiliza apenas a solicitação comprovadamente não gerada; histórico permanece.
                updated=c.execute('UPDATE trials SET kind=?,status="reserved",created=?,plan_id=?,context=?,response="",expires="",archived=0 WHERE id=? AND status="not_generated"',(kind,time.time(),state.get('plan_id'),json.dumps(context,ensure_ascii=False),previous['id']))
                if updated.rowcount!=1:
                    trial_unavailable()
                    c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
                    return None
                tid=previous['id']
            else:
                tid=c.execute('INSERT INTO trials(customer_id,kind,status,created,plan_id,context) VALUES(?,?,"reserved",?,?,?)',(customer['id'],kind,time.time(),state.get('plan_id'),json.dumps(context,ensure_ascii=False))).lastrowid
            result=(tid,channel,peer)
            state['pending_trial_id']=tid
            send('⏳ Estamos preparando seu teste. Aguarde; não é necessário clicar novamente.')
            audit(c,'bot','trial_reserved',tid)
        else:
            send('Não foi possível liberar este teste. Ele pode já ter sido solicitado ou a modalidade pode estar indisponível. Solicite ajuda para conferência.',[['contract','💳 Contratar'],['support:human','🛠️ Suporte'],BACK])
    elif action=='access_instructions' and customer:
        t=c.execute('SELECT context FROM trials WHERE customer_id=?',(customer['id'],)).fetchone()
        ctx=json.loads(t['context']) if t else {}
        a=c.execute('SELECT * FROM apps WHERE id=?',(ctx.get('trial_app_id',-1),)).fetchone()
        instructions=a['instructions'] if a else 'Abra o aplicativo escolhido e siga os campos de acesso recebidos. Use usuário, senha e endereço do servidor somente se o aplicativo solicitar. Se houver dúvida, peça ajuda.'
        from .tutorials import append_tutorial
        instructions=append_tutorial(c,instructions,text='como acessar entrar com acesso',app=ctx.get('app_name',''),topic='entrar')
        send('📲 Como acessar\nAplicativo: '+ctx.get('app_name','Confira os dados enviados')+'\n\n'+instructions,[['trial_contract','💳 Contratar meu plano'],['access_help','🆘 Preciso de ajuda'],BACK])
    elif action=='trial_contract' and customer:
        t=c.execute('SELECT plan_id FROM trials WHERE customer_id=?',(customer['id'],)).fetchone()
        if t and t['plan_id']:
            state['plan_id']=t['plan_id']
            state['purpose']='purchase'
            profile('payment')
        else:
            send('Escolha o plano que deseja contratar.',[PLANS_BACK,BACK])
    elif action in ('apps','apps_list','apps_owned','apps_recommend'):
        state.clear()
        state['purpose']='activation'
        apps=c.execute('SELECT * FROM apps WHERE active=1 AND license_type="paid" AND price>0 ORDER BY name').fetchall()
        if apps:
            send('📺 Ativação de Apps Smart\n\nAtivação de aplicativos para Smart TVs, Android TV e TV Box. Escolha um aplicativo para consultar preço, validade e compatibilidade. A licença do app é independente da assinatura Shelby Systems.',[[f'app:{a["id"]}',f'📲 {a["name"]} · {money(a["price"])}'] for a in apps]+[faq('apps'),BACK])
        else:
            send('📺 Ativação de Apps Smart\n\nNo momento não há aplicativos disponíveis para ativação. Nossa equipe atualizará o catálogo em breve.',[faq('apps'),BACK])
    elif action.startswith('app:'):
        a=c.execute('SELECT * FROM apps WHERE id=? AND active=1 AND license_type="paid" AND price>0',(action.split(':',1)[1],)).fetchone()
        if a:
            state.clear()
            state.update(activation_app=a['id'],purpose='activation')
            instructions=(a['instructions'] or '').strip()
            msg=f'📺 {a["name"]}\n\n💳 Ativação: {money(a["price"])}\n⏰ Validade: {a["validity"]}\nTVs compatíveis: {a["brands"] or "Consulte a equipe"}'
            if instructions:
                msg+='\n\n'+instructions
            msg+='\n\nNossa equipe confirmará a compatibilidade e orientará a ativação após a confirmação do pagamento.'
            send(msg,[['app_contract','💳 Solicitar ativação'],faq('app'),['apps_list','📱 Ver outros aplicativos'],BACK])
        else:
            send('Este aplicativo não está disponível no momento.',[['apps_list','📱 Ver aplicativos'],BACK])
    elif action=='app_contract' and state.get('activation_app'):
        a=c.execute('SELECT * FROM apps WHERE id=? AND active=1 AND license_type="paid" AND price>0',(state['activation_app'],)).fetchone()
        if a:
            state['await']='activation_data'
            send('📋 Envie por texto os dados de identificação exigidos pelo aplicativo (por exemplo, MAC e chave do dispositivo).\n\n'+(a['instructions'] or 'Confira esses dados na tela de ativação do app.')+'\n\nNão envie senha da sua conta. Nossa equipe confere os dados antes da ativação.',[['apps','↩️ Aplicativos'],BACK])
        else:
            send('Selecione um aplicativo disponível.',[['apps_list','📱 Ver aplicativos'],BACK])
    elif action=='client_area' or action.startswith('ca_'):
        client_area(action)
    elif action.startswith('faq:'):
        ctx=action[4:]
        if ctx in SERVICE_ITEMS:
            cat=ctx.split(':',1)[0].replace('svc_','')
            label=f"{SERVICE_LABELS[cat]} · {SERVICE_ITEMS[ctx]}"
            tut_cat=FAQ_CONTEXTS.get(cat,('','geral'))[1]
        elif ctx=='app' and state.get('activation_app'):
            row=c.execute('SELECT name FROM apps WHERE id=?',(state['activation_app'],)).fetchone()
            label=f"Ativação de Apps Smart · {row['name']}" if row else 'Ativação de Apps Smart'
            tut_cat='app_tv'
        else:
            label,tut_cat=FAQ_CONTEXTS.get(ctx,('Shelby Systems','geral'))
        state['support_path']=True
        state['faq_context']=label
        state['faq_tutorial_category']=tut_cat
        state['ai_category']=f'Dúvidas · {label}'
        state['category']=state['ai_category']
        state['await']='human'
        if ai_on:
            send(f'❓ Tirar dúvidas · {label}\n\nDescreva sua dúvida ou problema por texto. Eu, o Shelby, já sei que você veio de {label} e tento resolver na hora; se precisar, chamo um especialista.\n'+support_hours(c),[BACK])
        else:
            send(f'❓ Tirar dúvidas · {label}\n\nDescreva sua dúvida ou problema por texto. Nossa equipe receberá sua solicitação.\n'+support_hours(c),[BACK])
    elif action=='support':
        opts=[['support:access','🔐 Problema com meu acesso'],['support:playback','📶 Travamentos ou conteúdo'],['support:app','📲 Ajuda com aplicativo'],['support:payment','💳 Pagamento ou pedido'],['support:human','🛠️ Suporte']]
        if customer and customer['ever_client'] and setting(c,'support_group_url'):
            opts.append([setting(c,'support_group_url'),'🤝 Grupo de suporte'])
        send('🛠 Suporte Shelby Systems\nComo podemos ajudar?\n'+support_hours(c),opts+[BACK],key='support')
    elif action in ['support:access','support:playback'] and identified(action):
        t=c.execute('SELECT * FROM trials WHERE customer_id=?',(customer['id'],)).fetchone()
        v=validity(customer['expires']) if customer['ever_client'] else validity(t['expires']) if t else None
        if v is False:
            send('Sua assinatura venceu. Você pode renovar para continuar.' if customer['ever_client'] else 'Seu teste terminou. Escolha um plano para continuar; não será liberado outro teste.',[['renew','🔄 Renovar acesso'] if customer['ever_client'] else ['plans','💳 Contratar um plano'],['support:human','🛠️ Suporte'],BACK])
        elif v is None:
            humans('Conferir validade','Não foi possível confirmar a validade do acesso no cadastro.')
        else:
            state['await']='support_problem'
            state['support_path']=True
            send('Seu acesso está dentro da validade. Descreva o problema por texto, incluindo dispositivo, aplicativo e mensagem de erro. Não envie senhas.',[['support:human','🛠️ Suporte'],BACK])
    elif action=='support:payment' and identified('support:payment'):
        orders=c.execute('SELECT id,status,amount FROM orders WHERE customer_id=? ORDER BY id DESC LIMIT 5',(customer['id'],)).fetchall()
        statuses={'awaiting_payment':'Aguardando Pix','review':'Aguardando conferência','paid':'Pagamento confirmado','fulfilled':'Entregue','cancelled':'Cancelado'}
        send('\n'.join(f'Pedido #{o["id"]} · {money(o["amount"])} · {statuses.get(o["status"],o["status"])}' for o in orders) if orders else 'Nenhum pedido encontrado no seu cadastro.',[['support:human','👤 Solicitar conferência'],BACK])
        # Conferência de pagamento sempre vai para a equipe (a IA nunca confirma pagamentos).
        state['human_direct']='Conferência de pagamento'
    elif action=='support:human' and ai_on and state.get('human_direct')!='Conferência de pagamento':
        state['support_path']=True
        # v2.5.4: o Shelby se apresenta, pede detalhes e só chama a equipe após tentar (ou se a IA decidir).
        if attempts()>=sai.min_attempts(c):
            humans(state.get('ai_category') or 'Suporte após IA','Cliente pediu um atendente após a orientação da IA.')
        elif not state.get('human_requested'):
            human_intro()
        else:
            polite_insist()
    elif action in ['support:human','support:app','access_help']:
        if action!='support:human' or not any(o[0]=='support:human' and 'conferência' in o[1].lower() for o in state.get('options',[])):
            state.pop('human_direct',None)
        state['category']='Aplicativo' if action in ['support:app','access_help'] else 'Atendimento'
        state['await']='human'
        state['support_path']=True
        if ai_on and state.get('human_direct')!='Conferência de pagamento':
            send('✍️ Descreva brevemente o que precisa por texto. Eu, o Shelby, tento resolver na hora e, se precisar, chamo um especialista da nossa equipe.\n'+support_hours(c),[BACK],key='support_human')
        else:
            send('Descreva brevemente o que precisa por texto. Nossa equipe receberá sua solicitação.\n'+support_hours(c),[BACK],key='support_human')
    elif action=='ai_ok':
        for key in ('ai_history','ai_rounds','ai_category','ai_job','support_path'):
            state.pop(key,None)
        state.pop('await',None)
        send('😊 Que bom que consegui ajudar! Se precisar de algo mais, é só me chamar.',[BACK])
    elif action=='access_ok':
        send('Ótimo! Aproveite seu acesso.',[['trial_contract','💳 Contratar meu plano'],BACK])
    if action and not sent and result is None:
        send('Essa etapa expirou. Escolha uma opção para continuar.',HOME,key='expired')
    c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
    return result
