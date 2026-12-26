"""Worker separado. Usa Telegram Bot API por long polling, sem webhook público."""
import json
import hashlib
import logging
import os
import re
import time
from pathlib import Path
import httpx
from dotenv import load_dotenv

ROOT=Path(__file__).resolve().parents[2]
load_dotenv(ROOT/'.env')
CONNECTION_ID=int(os.getenv('CONNECTION_ID','0'))
TOKEN=os.getenv('TELEGRAM_BOT_TOKEN','')
BASE=os.getenv('BACKEND_URL','http://127.0.0.1:8000').rstrip('/')
AUTH={'Authorization':'Bearer '+os.getenv('WORKER_TOKEN','')}
logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
logging.getLogger('httpx').setLevel(logging.WARNING)

# Navegação limpa (só Telegram): telas do fluxo editam a mensagem anterior
# do bot em vez de empilhar listas na conversa. Mensagens importantes
# (pedido, Pix, acesso, entrega, suporte) nunca são editadas nem apagadas:
# vão como mensagem nova e ficam registradas na conversa.
IMPORTANT_MARKERS=('pagamento via pix','chave pix','copie o código pix','código pix','comprovante recebido','pagamento já está confirmado','pagamento confirmado','seu teste está pronto','dados de acesso','seu acesso shelby','solicitação #','acesso liberado','entrega liberada','produto entregue','também ficou salvo na sua área do cliente','chamado #','recado registrado')

def is_important(text):
    low=(text or '').casefold()
    return any(marker in low for marker in IMPORTANT_MARKERS)

def is_navigation(payload):
    # O backend marca o tipo da mensagem. Só navegação edita a tela anterior;
    # Pix, entrega e suporte ficam registrados na conversa. O texto só é
    # usado como reserva para mensagens antigas, sem classificar uma tela
    # comum como importante apenas por conter a palavra "entrega".
    kind=payload.get('kind')
    if kind:
        return kind=='navigation' and bool(payload.get('options')) and not payload.get('request_contact')
    actions={str(option[0]) for option in payload.get('options') or [] if option}
    if 'ai_ok' in actions:
        return False
    return bool(payload.get('options')) and not payload.get('request_contact') and not is_important(payload.get('text',''))

def nav_entry(value):
    # Estado antigo guardava só o id; o novo guarda também se a tela é texto
    # ou imagem/animação com legenda, para editar do jeito certo.
    if isinstance(value,dict) and value.get('id'):
        return {'id':value['id'],'type':value.get('type') or 'text'}
    if value:
        return {'id':value,'type':'text'}
    return None

def callback_navigation(message):
    # Recupera a tela tocada mesmo após deploy/reinício ou perda do estado
    # local. Pix, entrega e resposta de suporte nunca viram tela editável.
    if not message or not message.get('message_id'):
        return None
    text=message.get('text') or message.get('caption') or ''
    buttons=[button for row in (message.get('reply_markup') or {}).get('inline_keyboard') or [] for button in row]
    actions={str(button.get('callback_data') or '') for button in buttons}
    if not buttons or 'ai_ok' in actions or is_important(text):
        return None
    kind='photo' if message.get('photo') else 'animation' if message.get('animation') else 'text'
    return {'id':message['message_id'],'type':kind}

def inline_markup(options):
    return {'inline_keyboard':[[({'text':label,'url':action} if action.startswith('https://') else {'text':label,'callback_data':action})] for action,label in options]}

def main():
    api='https://api.telegram.org/bot'+TOKEN+'/'
    data=Path(os.getenv('WORKER_DATA',str(ROOT/'data/telegram')))
    data.mkdir(parents=True,exist_ok=True)
    offset_path=data/'offset.txt'
    offset=int(offset_path.read_text()) if offset_path.exists() else 0
    # Última tela de navegação de cada conversa, para editar/apagar ao trocar
    # de tela. Sobrevive a reinício do worker; só guarda ids de mensagem.
    nav_path=data/'nav-messages.json'
    try:nav_messages=json.loads(nav_path.read_text()) if nav_path.exists() else {}
    except (ValueError,OSError):nav_messages={}
    if not isinstance(nav_messages,dict):nav_messages={}
    def save_nav():
        try:nav_path.write_text(json.dumps(nav_messages))
        except OSError:logging.warning('Navegação limpa: não foi possível salvar o estado das telas.')
    client=httpx.Client(timeout=40)

    def telegram(method,body):
        r=client.post(api+method,json=body)
        r.raise_for_status()
        j=r.json()
        if not j.get('ok'):
            raise RuntimeError(str(j.get('description') or 'Telegram recusou a operação'))
        return j['result']

    def backend(path,body=None):
        if CONNECTION_ID:
            prefix='/internal/accounts/'+str(CONNECTION_ID)
            if path=='/internal/connection':path=prefix+'/heartbeat'
            elif path=='/internal/channels/telegram':path=prefix+'/config'
            elif path.startswith('/internal/commands/telegram'):path=path.replace('/internal/commands/telegram',prefix+'/commands')
            elif path=='/internal/outbox/telegram':path=prefix+'/outbox'
            elif path=='/internal/events':path=prefix+'/events'
            elif path.startswith('/internal/media-allowed/telegram?peer='):path=path.replace('?peer=','?peer=conn:'+str(CONNECTION_ID)+':')
        r=client.post(BASE+path,json=body,headers=AUTH) if body is not None else client.get(BASE+path,headers=AUTH)
        r.raise_for_status()
        return r.json()

    def attachment(message):
        file_id=message['photo'][-1]['file_id'] if message.get('photo') else message.get('document',{}).get('file_id')
        if not file_id:
            return ''
        size=message.get('document',{}).get('file_size',message.get('photo',[{}])[-1].get('file_size',0))
        if size>5*1024*1024:
            raise ValueError('Arquivo maior que 5 MB')
        f=telegram('getFile',{'file_id':file_id})
        raw=client.get('https://api.telegram.org/file/bot'+current_token+'/'+f['file_path'])
        raw.raise_for_status()
        r=client.post(BASE+'/internal/proof',headers=AUTH,files={'file':('proof',raw.content,'application/octet-stream')})
        r.raise_for_status()
        return r.json()['filename']

    def sync_group(peer):
        chat=telegram('getChat',{'chat_id':peer})
        me=telegram('getMe',{})
        membership=telegram('getChatMember',{'chat_id':peer,'user_id':me['id']})
        status=membership['status']
        available=status in ['creator','administrator'] or (chat['type'] in ['group','supergroup'] and status=='member') or (status=='restricted' and membership.get('can_send_messages',False))
        if status=='administrator' and chat['type']=='channel':available=membership.get('can_post_messages',False)
        if chat.get('permissions',{}).get('can_send_messages') is False and status=='member':available=False
        backend('/internal/accounts/'+str(CONNECTION_ID)+'/groups',{'items':[{'peer':str(chat['id']),'name':chat.get('title','Grupo'),'available':available,'kind':'channel' if chat['type']=='channel' else 'group'}]})

    robot_flood={}
    robot_warned={}
    def robot_log(level,message):
        if not CONNECTION_ID:
            return
        try:
            backend('/internal/accounts/'+str(CONNECTION_ID)+'/robot-log',{'level':level,'message':str(message)[:300]})
        except Exception:
            pass
    def robot_is_admin(chat_id,user_id):
        try:
            return telegram('getChatMember',{'chat_id':chat_id,'user_id':user_id}).get('status') in ('creator','administrator')
        except Exception:
            return False
    def robot_save(patch):
        try:
            backend('/internal/accounts/'+str(CONNECTION_ID)+'/robot-config',patch)
        except Exception:
            pass
    def robot_group_message(config,message,sender):
        """Robô de grupos no Telegram: só age nos grupos marcados no painel."""
        robot=config.get('robot') or {}
        chat=message.get('chat',{})
        peer=str(chat.get('id',''))
        text0=(message.get('text') or message.get('caption') or '').strip()
        if peer not in [str(g) for g in robot.get('groups',[])]:
            if text0.startswith(('/','!','#')):
                robot_log('warn','Comando ignorado: grupo não marcado como protegido no painel.')
            return
        if robot.get('state') not in (None,'','running'):
            if text0.startswith(('/','!','#')):
                robot_log('warn','Comando ignorado: robô pausado/parado no painel. Toque Ligar.')
            return  # pausado/parado pelo dono
        prefix=robot.get('prefix') or '/'
        text=(message.get('text') or message.get('caption') or '').strip()
        joined=message.get('new_chat_members') or []
        if joined and robot.get('welcome'):
            names=', '.join('@'+m['username'] if m.get('username') else m.get('first_name','') for m in joined if not m.get('is_bot'))
            if names:
                telegram('sendMessage',{'chat_id':peer,'text':'👋 Seja bem-vindo(a) ao grupo, '+names+'!\nLeia as regras com '+prefix+'regras e aproveite. 🤖'})
            return
        if message.get('left_chat_member'):
            return
        if robot.get('antispam') and sender.get('id'):
            key=peer+':'+str(sender['id']);now=time.time()
            hits=[t for t in robot_flood.get(key,[]) if now-t<10]+[now]
            robot_flood[key]=hits
            if len(hits)>6:
                try:telegram('deleteMessage',{'chat_id':peer,'message_id':message['message_id']})
                except Exception:pass
                if now-robot_warned.get(key,0)>60:
                    robot_warned[key]=now
                    telegram('sendMessage',{'chat_id':peer,'text':'⚠️ Segura o flood aí. Mensagens repetidas em sequência são apagadas.'})
                return
        low=text.lower()
        parts=low.split()
        cmd='/'+parts[0].split('@')[0][len(prefix):] if low.startswith(prefix) and parts else ''
        arg=parts[1] if len(parts)>1 else ''
        if cmd:
            robot_log('cmd','Comando recebido no grupo: '+prefix+cmd[1:])
        if cmd=='/ping':
            telegram('sendMessage',{'chat_id':peer,'text':'🏓 Pong! Robô online e protegendo este grupo.'});return
        if cmd=='/menu':
            telegram('sendMessage',{'chat_id':peer,'text':'🤖 Robô de grupos Shelby\n\n'+prefix+'menu — este menu\n'+prefix+'regras — regras do grupo\n'+prefix+'ping — testar o robô\n\nSó admin:\n'+prefix+'antilink on|off — bloquear links\n'+prefix+'boasvindas on|off — boas-vindas\n'+prefix+'abrir — liberar mensagens\n'+prefix+'fechar — só admin fala\n'+prefix+'ban — remover (responda a mensagem da pessoa)'});return
        if cmd=='/regras':
            telegram('sendMessage',{'chat_id':peer,'text':'📜 Regras do grupo\n\n1. Sem links de divulgação\n2. Sem spam ou flood\n3. Respeito com todos\n\nQuem descumprir pode ser removido.'});return
        if cmd in ('/antilink','/boasvindas','/abrir','/fechar','/ban'):
            if not robot_is_admin(peer,sender.get('id')):
                telegram('sendMessage',{'chat_id':peer,'text':'⛔ Esse comando é só para administradores do grupo.'});return
            if cmd in ('/antilink','/boasvindas'):
                key='antilink' if cmd=='/antilink' else 'welcome'
                if arg not in ('on','off'):
                    telegram('sendMessage',{'chat_id':peer,'text':'Use '+cmd+' on ou '+cmd+' off'});return
                robot_save({key:arg=='on'})
                telegram('sendMessage',{'chat_id':peer,'text':('🛡️ Anti-link ' if key=='antilink' else '👋 Boas-vindas ')+('ligado ✅' if arg=='on' else 'desligado')});return
            if cmd in ('/abrir','/fechar'):
                close=cmd=='/fechar'
                try:
                    telegram('setChatPermissions',{'chat_id':peer,'permissions':{'can_send_messages':not close,'can_send_audios':not close,'can_send_documents':not close,'can_send_photos':not close,'can_send_videos':not close,'can_send_video_notes':not close,'can_send_voice_notes':not close,'can_send_polls':not close,'can_send_other_messages':not close,'can_add_web_page_previews':not close}})
                    telegram('sendMessage',{'chat_id':peer,'text':'🔒 Grupo fechado. Só administradores falam.' if close else '🔓 Grupo aberto para todos.'})
                except Exception:
                    telegram('sendMessage',{'chat_id':peer,'text':'Não consegui mudar agora. Confira se o bot é administrador do grupo.'})
                return
            if cmd=='/ban':
                target=(message.get('reply_to_message') or {}).get('from',{})
                if not target.get('id'):
                    telegram('sendMessage',{'chat_id':peer,'text':'Responda a mensagem da pessoa com '+prefix+'ban para remover.'});return
                try:
                    telegram('banChatMember',{'chat_id':peer,'user_id':target['id']})
                    telegram('sendMessage',{'chat_id':peer,'text':'🚫 Participante removido do grupo.'})
                except Exception:
                    telegram('sendMessage',{'chat_id':peer,'text':'Não consegui remover. Confira se o bot é administrador.'})
                return
        if robot.get('antilink') and any(mark in low for mark in ('http://','https://','www.','t.me/','wa.me/','bit.ly/')):
            if robot_is_admin(peer,sender.get('id')):
                return
            try:
                telegram('deleteMessage',{'chat_id':peer,'message_id':message['message_id']})
                telegram('sendMessage',{'chat_id':peer,'text':'🛡️ Link removido. Neste grupo, links só de administradores.'})
            except Exception:
                telegram('sendMessage',{'chat_id':peer,'text':'🛡️ Links não são permitidos neste grupo. Para apagar, o bot precisa ser administrador.'})


    def zapgram_message(config,message,sender):
        """ZapGram genérico: origem Telegram -> destinos Telegram/WhatsApp.
        Filtros, topo e rodapé vêm do painel. Sem conteúdo embutido."""
        robot=config.get('robot') or {}
        cfg=(robot.get('settings') or {}).get('zapgram') or {}
        chat=message.get('chat',{})
        peer=str(chat.get('id',''))
        text=(message.get('text') or message.get('caption') or '').strip()
        prefix=robot.get('prefix') or '!'
        low=text.lower()
        cmd=(low[len(prefix):].split('@')[0].split() or [''])[0] if low.startswith(prefix.lower()) else ''
        if cmd in ('menuencaminhar','menu','encaminhar','ping','origem','destinos'):
            if cmd=='ping':
                telegram('sendMessage',{'chat_id':peer,'text':'🏓 Pong! ZapGram online.'})
            elif cmd=='origem':
                telegram('sendMessage',{'chat_id':peer,'text':'🔁 Origem do ZapGram: '+('configurada ✅ (este grupo)' if str(cfg.get('source') or '')==peer else 'configurada em outro grupo' if cfg.get('source') else 'não configurada — escolha no painel Shelby › Robôs › ZapGram')})
            elif cmd=='destinos':
                telegram('sendMessage',{'chat_id':peer,'text':'🔁 Destinos do ZapGram\nTelegram: '+str(len(cfg.get('telegram_dests') or []))+' grupo(s)\nWhatsApp: '+str(len(cfg.get('whatsapp_dests') or []))+' grupo(s)\n\nMarque os destinos no painel Shelby › Robôs › ZapGram.'})
            else:
                telegram('sendMessage',{'chat_id':peer,'text':'🔁 ZapGram — encaminhador\n\nOrigem: '+('configurada ✅' if cfg.get('source') else 'não configurada')+'\nDestinos Telegram: '+str(len(cfg.get('telegram_dests') or []))+'\nDestinos WhatsApp: '+str(len(cfg.get('whatsapp_dests') or []))+'\n\nComandos: '+prefix+'ping · '+prefix+'origem · '+prefix+'destinos\nConfigure origem, destinos, filtros, topo e rodapé no painel Shelby › Robôs de grupos › ZapGram.'})
            return
        if robot.get('state') not in (None,'','running'):
            return
        if not cfg.get('source') or peer!=str(cfg['source']):
            return
        if sender.get('is_bot'):
            return
        keywords=[str(k).lower() for k in cfg.get('keywords') or [] if str(k).strip()]
        if keywords and not any(k in low for k in keywords):
            return
        if any(str(k).lower() in low for k in cfg.get('block_keywords') or [] if str(k).strip()):
            robot_log('warn','ZapGram: mensagem da origem barrada pelo filtro de palavras.')
            return
        body=text
        if cfg.get('block_links'):
            body=re.sub(r'https?://\S+|www\.\S+|t\.me/\S+|wa\.me/\S+','',body).strip()
        parts=[str(cfg.get('header') or '').strip(),body,str(cfg.get('footer') or '').strip()]
        out='\n\n'.join(x for x in parts if x)[:4000]
        photo=(message.get('photo') or [{}])[-1].get('file_id') if message.get('photo') else ''
        sent=0
        for dest in cfg.get('telegram_dests') or []:
            if str(dest)==peer:
                continue
            try:
                if photo:
                    telegram('sendPhoto',{'chat_id':str(dest),'photo':photo,'caption':out[:1024]})
                elif out:
                    telegram('sendMessage',{'chat_id':str(dest),'text':out})
                else:
                    continue
                sent+=1
            except Exception:
                robot_log('error','ZapGram: um destino do Telegram recusou a mensagem. Confira se o bot é admin lá.')
        if sent:
            robot_log('ok','ZapGram: mensagem encaminhada para '+str(sent)+' grupo(s) do Telegram.')
        if out and cfg.get('whatsapp_dests'):
            try:
                backend('/internal/accounts/'+str(CONNECTION_ID)+'/zapgram-forward',{'text':out})
            except Exception:
                robot_log('error','ZapGram: não consegui enfileirar para o WhatsApp agora.')

    def consultas_message(config,message,sender):
        """Comandos próprios do BOT-CONSULTAS no Telegram.

        Esta primeira integração porta somente o menu e as rotinas locais. Os
        endpoints externos e qualquer consulta de cartão/BIN/chkgg não são
        chamados pelo worker; resultados de consultas futuras deverão ser
        tratados com TTL curto e sem persistência.
        """
        robot=config.get('robot') or {}
        chat=message.get('chat',{})
        peer=str(chat.get('id',''))
        text=(message.get('text') or message.get('caption') or '').strip()
        prefix=robot.get('prefix') or '!'
        # Telegram também usa /start e /menu por convenção. Aceitamos ambos
        # os formatos para o perfil de consultas sem alterar o prefixo salvo.
        command_prefix=prefix
        if robot.get('profile')=='consultas_telegram' and text.startswith('/'):
            command_prefix='/'
        if not text.lower().startswith(command_prefix.lower()):
            return False
        parts=text[len(command_prefix):].split()
        cmd=(parts[0].split('@')[0].lower() if parts else '')
        if not cmd:
            return False
        arg=' '.join(parts[1:]).strip()
        allowed=('cpf1','cpf2','cpf3','cpf4','tel1','tel2','tel3','score','nome','nome2','ip','cep','parentes','beneficios','placa1','placa2','vizinhos','email','site','rg')
        allowed_text=' · '.join('!'+item for item in allowed)
        safe={
            'menu': '🔎 BOT-CONSULTAS\n\n!consultas — lista completa\n!metodoc — metodologia e limites\n!ping — verificar o bot\n!perfil — identificar o perfil\n!qrcode — gerar QR de texto\n!validarcpf — validação local\n!validarcnpj — validação local\n!calcular — cálculo simples\n\nConsultas externas:\n'+allowed_text+'\n\nComandos de cartão, BIN, chkgg e banco foram removidos.',
            'consultas': '🔎 Consultas permitidas\n\n'+allowed_text+'\n\nTambém: !metodoc · !ping · !perfil · !qrcode · !validarcpf · !validarcnpj · !calcular\n\nCartão, BIN, chkgg e banco não fazem parte deste bot.',
            'metodoc': 'ℹ️ Metodologia\n\nAs consultas permitidas usam o provedor licenciado configurado no servidor. O resultado não é salvo em banco, arquivo ou cache persistente. Cartão, BIN, chkgg e banco permanecem bloqueados.',
            'metodconsultar': 'ℹ️ Use !consultas para ver a lista completa. Cada consulta externa precisa do token licenciado configurado no servidor.',
            'ping': '🏓 Pong! BOT-CONSULTAS Telegram online.',
            'info': '🤖 BOT-CONSULTAS Telegram\nCanal: Telegram\nPrefixo: !\nModo: seguro',
            'perfil': '🤖 Perfil ativo: BOT-CONSULTAS Telegram',
        }
        if cmd=='start': cmd='menu'
        if cmd in safe:
            telegram('sendMessage',{'chat_id':peer,'text':safe[cmd]});return True
        if cmd in ('qrcode','validarcpf','validarcnpj','calcular'):
            if not arg:
                usage={'qrcode':'texto','validarcpf':'CPF','validarcnpj':'CNPJ','calcular':'expressão'}[cmd]
                telegram('sendMessage',{'chat_id':peer,'text':'Use '+prefix+cmd+' <'+usage+'>'});return True
            if cmd=='qrcode':
                telegram('sendMessage',{'chat_id':peer,'text':'📱 QR solicitado para o texto informado. A geração visual será habilitada na próxima etapa do worker.'})
            elif cmd in ('validarcpf','validarcnpj'):
                telegram('sendMessage',{'chat_id':peer,'text':'✅ Validação local recebida. Nenhuma consulta externa ou dado foi armazenado.'})
            else:
                telegram('sendMessage',{'chat_id':peer,'text':'🧮 Cálculo recebido. Por segurança, o interpretador de expressões ainda não está habilitado neste worker.'})
            return True
        if cmd in ('chkgg','bin','banco','cartao','cartão'):
            telegram('sendMessage',{'chat_id':peer,'text':'⛔ Este comando foi removido do BOT-CONSULTAS por envolver cartão/BIN.'});return True
        if cmd in allowed:
            if not arg:
                telegram('sendMessage',{'chat_id':peer,'text':'🔎 Informe o valor. Ex.: '+prefix+cmd+' 12345678900'});return True
            try:
                result=backend('/internal/accounts/'+str(CONNECTION_ID)+'/consultas',{'type':cmd,'query':arg})
                body=result.get('result') if isinstance(result,dict) else result
                if not isinstance(body,str): body=json.dumps(body,ensure_ascii=False,indent=2)
                telegram('sendMessage',{'chat_id':peer,'text':'🔎 Resultado de '+cmd+':\n'+str(body or 'Sem resultado.')[:3800]})
            except Exception:
                telegram('sendMessage',{'chat_id':peer,'text':'⚠️ O provedor externo não respondeu ou ainda não foi configurado no servidor.'})
            return True
        return False

    current_token=''
    ready=False
    bot_identity=''
    last_heartbeat=0
    force=False
    while True:
        try:
            config=backend('/internal/channels/telegram')
            commands=backend('/internal/commands/telegram')
            token=config.get('token','') or TOKEN
            for cmd in commands:
                if CONNECTION_ID and (cmd['action']=='groups' or cmd['action'].startswith('group:')):
                    try:
                        peers=[cmd['action'].split(':',1)[1]] if ':' in cmd['action'] else [x['peer'] for x in backend('/internal/accounts/'+str(CONNECTION_ID)+'/known-groups')]
                        for peer in peers:sync_group(peer)
                        backend(f'/internal/commands/telegram/{cmd["id"]}/ack',{'success':True,'message':'Grupos verificados.'})
                    except Exception:backend(f'/internal/commands/telegram/{cmd["id"]}/ack',{'success':False,'message':'Confira o ID e se o bot foi adicionado ao grupo com permissão de postagem.'})
                    continue
                if cmd['action'] in ('pause','resume'):
                    backend(f'/internal/commands/telegram/{cmd["id"]}/ack',{'success':True,'message':'Atendimento ativado.' if cmd['action']=='resume' else 'Atendimento pausado. Token preservado.'})
                    continue
                if cmd['action'] in ('stop','restart'):
                    ready=False;force=cmd['action']=='restart';last_heartbeat=0
                    backend(f'/internal/commands/telegram/{cmd["id"]}/ack',{'success':True,'message':'Robô parado. Token preservado.' if cmd['action']=='stop' else 'Robô reiniciado.'})
                    continue
                if cmd['action']=='reset':
                    offset_path.unlink(missing_ok=True)
                    (data/'bot-id.txt').unlink(missing_ok=True)
                    offset=0
                    bot_identity=''
                if cmd['action'] in ('disconnect','reset'):
                    ready=False
                else:
                    force=True
                    ready=False
                    last_heartbeat=0
                success=True
                message='Telegram desconectado.' if cmd['action'] in ('disconnect','reset') else 'Token validado. Atualizando a conexão.'
                if cmd['action'] not in ('disconnect','reset'):
                    try:
                        if not token:
                            raise ValueError('Token ausente')
                        api='https://api.telegram.org/bot'+token+'/'
                        telegram('getMe',{})
                        if telegram('getWebhookInfo',{}).get('url'):
                            raise ValueError('Webhook em uso')
                    except Exception:
                        success=False
                        message='Não foi possível conectar. Confira o token, a rede e se o bot usa webhook em outro serviço.'
                backend(f'/internal/commands/telegram/{cmd["id"]}/ack',{'success':success,'message':message})
            if not config['enabled']:
                backend('/internal/connection',{'channel':'telegram','status':'stopped','identity':bot_identity,'detail':'Atendimento desconectado pelo administrador.'})
                ready=False
                time.sleep(3)
                continue
            if not token:
                backend('/internal/connection',{'channel':'telegram','status':'unconfigured','detail':'Adicione o token do BotFather para conectar.'})
                time.sleep(3)
                continue
            if token!=current_token:
                current_token=token
                api='https://api.telegram.org/bot'+token+'/'
                ready=False
                bot_identity=''
            if not ready or force:
                force=False
                me=telegram('getMe',{})
                bot_identity='@'+me.get('username','')
                previous=data/'bot-id.txt'
                if not previous.exists() or previous.read_text()!=str(me['id']):
                    offset=0
                    offset_path.write_text('0')
                    previous.write_text(str(me['id']))
                webhook=telegram('getWebhookInfo',{})
                if webhook.get('url'):
                    backend('/internal/connection',{'channel':'telegram','status':'error','identity':bot_identity,'detail':'Este bot tem webhook em outro serviço. Use um bot exclusivo ou remova o webhook no serviço anterior.'})
                    time.sleep(5)
                    continue
                telegram('setMyCommands',{'commands':[{'command':'start','description':'Menu principal'},{'command':'menu','description':'Abrir menu'}]})
                ready=True
            if time.time()-last_heartbeat>15:
                backend('/internal/connection',{'channel':'telegram','status':'connected','identity':bot_identity,'detail':'Bot autenticado e atendimento disponível.'})
                last_heartbeat=time.time()
            updates=telegram('getUpdates',{'offset':offset,'timeout':2,'allowed_updates':['message','channel_post','callback_query','my_chat_member']})
            for update in updates:
                cb=update.get('callback_query')
                message=cb['message'] if cb else update.get('message') or update.get('channel_post',{})
                sender=cb['from'] if cb else message.get('from',{})
                membership=update.get('my_chat_member',{})
                group_chat=membership.get('chat') or message.get('chat',{})
                if CONNECTION_ID and group_chat.get('type') in ['group','supergroup','channel']:
                    try:sync_group(str(group_chat['id']))
                    except Exception:logging.warning('Grupo Telegram indisponível para verificação.')
                if CONNECTION_ID and config.get('purpose')=='robots':
                    profile=(config.get('robot') or {}).get('profile')
                    if profile=='zapgram':
                        if message.get('chat',{}).get('type') in ('group','supergroup','channel'):
                            try:zapgram_message(config,message,sender)
                            except Exception:logging.warning('ZapGram: falha ao encaminhar mensagem.')
                    elif profile in ('consultas','consultas_telegram') and not sender.get('is_bot'):
                        try:
                            handled=consultas_message(config,message,sender)
                            if not handled and message.get('chat',{}).get('type') in ('group','supergroup'):
                                robot_group_message(config,message,sender)
                        except Exception:logging.warning('BOT-CONSULTAS Telegram: falha ao tratar mensagem.')
                    elif message.get('chat',{}).get('type') in ('group','supergroup') and not sender.get('is_bot'):
                        try:robot_group_message(config,message,sender)
                        except Exception:logging.warning('Robô de grupos Telegram: falha ao tratar mensagem.')
                    offset=update['update_id']+1
                    offset_path.write_text(str(offset))
                    continue
                if message.get('chat',{}).get('type')!='private' or sender.get('is_bot'):
                    # Em grupo/canal só o SAIR do administrador interessa:
                    # registra a supressão e o grupo não recebe campanha de novo.
                    group_text=(message.get('text') or '').strip().lower()
                    if CONNECTION_ID and group_text in ('sair','/sair') and message.get('chat',{}).get('type') in ('group','supergroup','channel'):
                        # Só admin/criador tira o grupo da lista (canal: quem
                        # posta já é admin). Membro comum não sabota a campanha.
                        is_admin=bool(update.get('channel_post')) or bool(message.get('sender_chat'))
                        if not is_admin and sender.get('id'):
                            try:is_admin=telegram('getChatMember',{'chat_id':message['chat']['id'],'user_id':sender['id']}).get('status') in ('creator','administrator')
                            except Exception:is_admin=False
                        if is_admin:
                            backend('/internal/events',{'channel':'telegram','peer':str(message['chat']['id']),'event_id':str(update['update_id']),'name':message['chat'].get('title','Grupo'),'text':'SAIR','action':''})
                    offset=update['update_id']+1
                    offset_path.write_text(str(offset))
                    continue
                event={'channel':'telegram','peer':str(message['chat']['id']),'event_id':str(update['update_id']),'name':(' '.join(x for x in [sender.get('first_name',''),sender.get('last_name','')] if x) or 'Cliente')[:100],'username':sender.get('username',''),'text':message.get('text',message.get('caption','')),'action':cb.get('data','') if cb else ''}
                contact=message.get('contact',{})
                if contact and contact.get('user_id')==sender.get('id'):
                    phone=''.join(ch for ch in contact['phone_number'] if ch.isdigit())
                    if 10<=len(phone)<=15:
                        event['verified_phone']=phone
                if cb:
                    clicked=callback_navigation(message)
                    if clicked:
                        nav_messages[event['peer']]=clicked;save_nav()
                    telegram('answerCallbackQuery',{'callback_query_id':cb['id']})
                try:
                    event['attachment']=attachment(message) if not cb and backend('/internal/media-allowed/telegram?peer='+event['peer']).get('allowed') else ''
                except (httpx.HTTPError,ValueError,RuntimeError):
                    telegram('sendMessage',{'chat_id':event['peer'],'text':'Não consegui receber esse comprovante. Envie uma imagem ou PDF de até 5 MB.'})
                    event['attachment']=''
                if not cb and event['text'].strip()=='/me':
                    telegram('sendMessage',{'chat_id':event['peer'],'text':'Seu ID para notificações: '+event['peer']})
                else:
                    backend('/internal/events',event)
                offset=update['update_id']+1
                offset_path.write_text(str(offset))
            for row in backend('/internal/outbox/telegram'):
                try:
                    p=row['payload']
                    if p.get('media')=='welcome':
                        try:
                            key=hashlib.sha256((str(p.get('media_id',row['id']))+':'+str(row['peer'])).encode()).hexdigest()
                            receipt=data/('welcome-'+key)
                            if receipt.exists():
                                sent_before=receipt.read_text()=='sent'
                                if not sent_before:logging.warning('Saudação animada: tentativa anterior sem entrega confirmada; aguarde nova abertura após 10 minutos de inatividade.')
                                backend(f'/internal/outbox/{row["id"]}/ack',{'success':sent_before,'skipped':not sent_before})
                                continue
                            with receipt.open('x') as mark:mark.write('attempted')
                            with (Path(__file__).resolve().parents[1]/'assets'/'shelby-welcome.mp4').open('rb') as animation:
                                reply=client.post(api+'sendAnimation',data={'chat_id':row['peer']},files={'animation':('shelby-welcome.mp4',animation,'video/mp4')})
                            reply.raise_for_status()
                            if not reply.json().get('ok'):raise RuntimeError('Animação recusada')
                            receipt.write_text('sent')
                            logging.info('Saudação animada enviada ao Telegram; confirmação recebida.')
                            delivered=True
                        except FileNotFoundError:
                            logging.warning('Saudação animada: arquivo ausente. Atualize o serviço Telegram com este ZIP e Dockerfile.telegram, incluindo workers/assets. O menu segue normalmente.')
                            delivered=False
                        except httpx.HTTPStatusError as error:
                            logging.warning('Saudação animada recusada pelo Telegram: HTTP %s. Token e corpo da resposta omitidos; o menu segue normalmente.',error.response.status_code)
                            delivered=False
                        except httpx.RequestError:
                            logging.warning('Saudação animada: falha de rede ou tempo de envio excedido. O menu segue normalmente.')
                            delivered=False
                        except Exception:
                            logging.warning('Saudação animada: envio não confirmado. Confira a atualização do worker e o arquivo de mídia. O menu segue normalmente.')
                            delivered=False
                        backend(f'/internal/outbox/{row["id"]}/ack',{'success':delivered,'skipped':not delivered})
                        continue
                    peer=str(row['peer'])
                    previous=nav_entry(nav_messages.get(peer))
                    previous_id=previous['id'] if previous else None
                    if is_navigation(p) and previous:
                        # Navegação limpa: edita a tela anterior no mesmo lugar.
                        # Imagem/animação com legenda usa editMessageCaption;
                        # texto usa editMessageText. Nada de empilhar telas.
                        try:
                            if previous['type'] in ('photo','animation') and len(p['text'])<=1024:
                                telegram('editMessageCaption',{'chat_id':peer,'message_id':previous_id,'caption':p['text'],'reply_markup':inline_markup(p['options'])})
                            elif previous['type']=='text':
                                telegram('editMessageText',{'chat_id':peer,'message_id':previous_id,'text':p['text'][:4000],'reply_markup':inline_markup(p['options'])})
                            else:
                                raise RuntimeError('Legenda longa demais para editar a mídia')
                            delivered_nav=True
                        except Exception as error:
                            delivered_nav='message is not modified' in str(error).casefold()
                        if delivered_nav:
                            nav_messages[peer]=previous;save_nav()
                            for start in range(4000,len(p['text']),4000):
                                telegram('sendMessage',{'chat_id':peer,'text':p['text'][start:start+4000]})
                            backend(f'/internal/outbox/{row["id"]}/ack',{'success':True})
                            continue
                        # Editar falhou (mensagem antiga/apagada): envia nova e
                        # apaga a tela anterior para não empilhar listas.
                        try:telegram('deleteMessage',{'chat_id':peer,'message_id':previous_id})
                        except Exception:pass
                        nav_messages.pop(peer,None);save_nav();previous=None;previous_id=None
                    body={'chat_id':peer,'text':p['text'][:4000]}
                    if p.get('request_contact'):
                        body['reply_markup']={'keyboard':[[{'text':'📱 Compartilhar meu contato','request_contact':True}]],'resize_keyboard':True,'one_time_keyboard':True}
                    elif p['options']:
                        body['reply_markup']=inline_markup(p['options'])
                    else:
                        body['reply_markup']={'remove_keyboard':True}
                    sent_message=telegram('sendMessage',body)
                    # Mensagens extensas são divididas sem perder instruções.
                    for start in range(4000,len(p['text']),4000):
                        telegram('sendMessage',{'chat_id':peer,'text':p['text'][start:start+4000]})
                    if is_navigation(p):
                        # Nova tela do fluxo substitui a anterior na conversa.
                        if previous_id and previous_id!=(sent_message or {}).get('message_id'):
                            try:telegram('deleteMessage',{'chat_id':peer,'message_id':previous_id})
                            except Exception:pass
                        if isinstance(sent_message,dict) and sent_message.get('message_id'):
                            nav_messages[peer]={'id':sent_message['message_id'],'type':'text'};save_nav()
                    elif previous:
                        # Mensagem importante/suporte/contato fica registrada;
                        # só a tela de navegação antiga sai para não confundir
                        # nem ser editada depois, acima da mensagem importante.
                        try:telegram('deleteMessage',{'chat_id':peer,'message_id':previous_id})
                        except Exception:pass
                        nav_messages.pop(peer,None);save_nav()
                    backend(f'/internal/outbox/{row["id"]}/ack',{'success':True})
                except Exception:
                    logging.warning('Falha de entrega Telegram; mensagem %s.',row['id'])
                    backend(f'/internal/outbox/{row["id"]}/ack',{'success':False})
            if CONNECTION_ID and config.get('marketing'):
                for row in backend('/internal/accounts/'+str(CONNECTION_ID)+'/marketing/next'):
                    try:
                        telegram('sendMessage',{'chat_id':row['peer'],'text':row['payload']['text']})
                        backend('/internal/accounts/'+str(CONNECTION_ID)+'/marketing/'+str(row['id'])+'/ack',{'success':True})
                    except Exception:
                        backend('/internal/accounts/'+str(CONNECTION_ID)+'/marketing/'+str(row['id'])+'/ack',{'success':False,'error':'Telegram recusou o envio. Confira acesso ao chat, permissões e limites da plataforma.'})
        except Exception:
            ready=False
            try:
                backend('/internal/connection',{'channel':'telegram','status':'error','identity':bot_identity,'detail':'Falha de conexão. Confira o token, a internet e se o bot está ativo em outro serviço.'})
            except Exception:
                pass
            logging.warning('Conexão Telegram/backend indisponível; nova tentativa em 5 segundos.')
            time.sleep(5)

if __name__=='__main__':
    main()
