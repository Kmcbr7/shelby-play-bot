"""Chamadas somente após solicitação elegível; nunca usadas nos testes locais."""
import re
import json
from html import unescape
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import httpx
from .db import db, setting, queue, audit
from .security import decrypt, encrypt
from .notifications import notify
from .master import is_master

from .trial_catalog import KINDS
from .provider_checks import prepare,load_config,PreflightError,explanation,runtime_error_code,supplier_error

def json_field(raw,path):
    value=raw
    for key in str(path).split('.'):
        if not isinstance(value,dict):return None
        value=value.get(key)
    return value

def parse_response(raw, mode, cfg):
    # Envelope reply observado no retorno real do fornecedor.
    envelope=raw if isinstance(raw,dict) else None
    if mode=='text' and isinstance(raw,str):
        try:envelope=json.loads(raw)
        except ValueError:pass
    if isinstance(envelope,dict) and isinstance(envelope.get('reply'),str):
        if supplier_error(envelope) or envelope.get('success') is False or envelope.get('error'):
            raise ValueError('Fornecedor retornou recusa')
        # reply é mensagem textual; outros objetos JSON continuam exigindo campos.
        raw=envelope['reply']
        mode='text'
    if mode == 'json':
        if not isinstance(raw,dict):raise ValueError('JSON sem objeto de acesso')
        # Campos configuráveis; caminhos como data.message também são aceitos.
        user = json_field(raw,cfg['user_field'])
        password = json_field(raw,cfg['password_field'])
        if not user or not password:
            message=json_field(raw,cfg['message_field'])
            if isinstance(message,str):
                return parse_response(message,'text',cfg)
            raise ValueError('Resposta sem credenciais reconhecidas')
        text = json_field(raw,cfg['message_field']) or f'✅ Usuário: {user}\n✅ Senha: {password}\n⏰ Vencimento: {json_field(raw,cfg["expiry_field"]) or "Consulte o suporte"}'
        expiry = json_field(raw,cfg['expiry_field']) or ''
    else:
        # Não encaminhar JSON bruto ao cliente só porque contém palavras de acesso.
        try:json_body=json.loads(str(raw))
        except (ValueError,TypeError):json_body=None
        if isinstance(json_body,(dict,list)):raise ValueError('Retorno JSON exige leitor JSON')
        text = unescape(re.sub(r'<[^>]*>', '', re.sub(r'(?i)<br\s*/?>|</p>|</div>', '\n', str(raw))))
        text = text.replace('*','')
        pattern = cfg['success_regex']
        if not pattern or not re.search(pattern, text, re.I) or not re.search(r'(?:Senha|Password)\s*:\s*\S+',text,re.I):
            raise ValueError('Padrão de sucesso não reconhecido')
        match = re.search(cfg['expiry_regex'], text, re.I) if cfg['expiry_regex'] else None
        expiry = match.group(1).strip() if match else ''
    # Remove assinatura/marca técnica sem remover URLs necessárias ao acesso.
    text = re.sub(r'(?im)^.*Equipe Power.*$', 'Equipe Shelby Systems', text)
    # Marca comercial não pode alterar DNS, URLs ou o nome técnico XCIPTV.
    chunks=re.split(r'(https?://[^\s<>]+)',text,flags=re.I)
    text=''.join(chunk if re.match(r'https?://',chunk,re.I) else re.sub(r'(?i)(?<!\w)IPTV(?:/P2P)?(?!\w)','Streaming',chunk) for chunk in chunks)
    expires = ''
    if expiry:
        try:
            expires = datetime.strptime(str(expiry), cfg['expiry_format']).replace(tzinfo=ZoneInfo('America/Sao_Paulo')).isoformat()
        except ValueError:
            try:
                d = datetime.fromisoformat(str(expiry).replace('Z','+00:00'))
                expires = d.replace(tzinfo=d.tzinfo or ZoneInfo('America/Sao_Paulo')).isoformat()
            except ValueError:
                pass
    return text, expires

def reply(c,channel,peer,message,options,trial_id,master=False):
    if master:
        principal=c.execute('SELECT channel,peer,verified_phone FROM master_trials WHERE id=?',(trial_id,)).fetchone()
        if not principal or not is_master(c,dict(principal)):return
    conv=c.execute('SELECT state,paused FROM conversations WHERE channel=? AND peer=?',(channel,peer)).fetchone()
    if conv and conv['paused']:return
    if conv:
        state=json.loads(conv['state'])
        marker='pending_master_trial_id' if master else 'pending_trial_id'
        if state.get(marker)==trial_id:
            state.pop(marker,None)
            state['options']=options
            c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
    queue(c,channel,peer,message,options,kind="important")

def generate(trial_id, channel, peer, master=False):
    table="master_trials" if master else "trials"
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if master:
            candidate=c.execute('SELECT * FROM master_trials WHERE id=? AND status="reserved"',(trial_id,)).fetchone()
            if not candidate:return
            if not is_master(c,{'channel':candidate['channel'],'peer':candidate['peer'],'verified_phone':candidate['verified_phone']}):
                c.execute('UPDATE master_trials SET status="cancelled",finished=?,detail="master_revoked" WHERE id=?',(time.time(),trial_id))
                audit(c,'system','master_trial_cancelled',trial_id)
                return
            channel,peer=candidate['channel'],candidate['peer']
        # Somente um worker assume esta reserva, mesmo sob concorrência.
        claimed=c.execute(f'UPDATE {table} SET status="requesting" WHERE id=? AND status="reserved"',(trial_id,))
        if claimed.rowcount!=1:
            return
        trial=c.execute(f'SELECT * FROM {table} WHERE id=?',(trial_id,)).fetchone()
        attempt=None if master else c.execute('INSERT INTO trial_attempts(trial_id,kind,status,created) VALUES(?,?,"requesting",?)',(trial_id,trial['kind'],time.time())).lastrowid
        secret=setting(c,'trial_url_'+trial['kind'])
        cfg,mode,method=load_config(c)
    dispatched=False
    detail='preflight'
    try:
        url=prepare(secret,cfg,mode,method)
        detail='http_client_configuration'
        with httpx.Client(timeout=30, follow_redirects=False) as client:
            # Depois deste ponto, uma falha NÃO comprova que o fornecedor deixou de gerar.
            dispatched=True
            detail='connection_or_timeout'
            response=client.request(method,url)
            from .provider_returns import capture
            capture(response,trial_id,master,attempt)
            detail='http_'+str(response.status_code)
            rejected=supplier_error(response.text) if len(response.content)<=100000 else None
            if rejected:
                detail=rejected
                raise ValueError('Fornecedor recusou a modalidade')
            response.raise_for_status()
            if len(response.content)>100000:
                detail='response_too_large'
                raise ValueError('Resposta excessiva')
            detail='response_not_recognized'
            body=response.json() if mode=='json' else response.text
        text,expires=parse_response(body,mode,cfg)
        text=re.sub(r'https?://prpainel\.online/api/chatbot/\S+','[link interno omitido]',text)
        with db() as c:
            c.execute(f'UPDATE {table} SET status="generated",response=?,expires=? WHERE id=?',(encrypt(text),expires,trial_id))
            if master:
                c.execute('UPDATE master_trials SET finished=?,detail="credentials_received" WHERE id=?',(time.time(),trial_id))
            else:
                c.execute('UPDATE trial_attempts SET status="generated",finished=?,detail="credentials_received" WHERE id=?',(time.time(),attempt))
            reply(c,channel,peer,('👑 Validação Master pronta!\n\n' if master else '✅ Seu teste está pronto!\n\n')+text+'\n\nUse os dados no aplicativo escolhido. Se precisar de configuração adicional, solicite ajuda.',([['master_catalog','⚡ Nova validação'],['master_history','📋 Minhas validações'],['master_home','👑 Área Master'],['home','↩️ Menu principal']] if master else [['access_instructions','📲 Como acessar'],['trial_contract','💳 Contratar meu plano'],['access_help','🆘 Preciso de ajuda'],['home','↩️ Menu principal']]),trial_id,master=master)
            audit(c,'master' if master else 'system','master_trial_generated' if master else 'trial_generated',trial_id)
    except Exception as exc:
        if isinstance(exc,PreflightError):detail=exc.code
        elif not dispatched and detail=='http_client_configuration':detail=runtime_error_code(exc)
        status='review' if dispatched else 'not_generated'
        with db() as c:
            c.execute(f'UPDATE {table} SET status=? WHERE id=?',(status,trial_id))
            if master:
                c.execute('UPDATE master_trials SET finished=?,detail=? WHERE id=?',(time.time(),detail,trial_id))
                reply(c,channel,peer,'👑 Validação Master: '+(('sem confirmação de geração. '+explanation(detail)['title']+'. '+explanation(detail)['hint'] if detail=='provider_invalid_plan' else 'sem confirmação de geração. Confira o fornecedor antes de iniciar outra validação.') if dispatched else 'requisição não enviada. '+explanation(detail)['title']+'. Abra Testes → Diagnóstico local no painel.'),[['master_history','📋 Minhas validações'],['master_home','👑 Área Master'],['home','↩️ Menu principal']],trial_id,master=True)
                audit(c,'master','master_trial_'+status,trial_id)
                return
            c.execute('UPDATE trial_attempts SET status=?,finished=?,detail=? WHERE id=?',(status,time.time(),detail,attempt))
            if dispatched:
                if not c.execute('SELECT 1 FROM tickets WHERE customer_id=? AND category="Teste" AND status="open"',(trial['customer_id'],)).fetchone():
                    c.execute('INSERT INTO tickets(customer_id,channel,peer,category,summary,created) VALUES(?,?,?,?,?,?)',(trial['customer_id'],channel,peer,'Teste','Tentativa sem confirmação. Conferir no fornecedor antes de autorizar nova tentativa. Diagnóstico: '+detail,time.time()))
                message='🔎 Não conseguimos confirmar a geração do seu teste. Isso não significa que você recebeu ou usou o acesso. A equipe precisa conferir no fornecedor antes de uma nova tentativa.'
                opts=[['trial_review','👤 Solicitar conferência'],['trial_status','🔎 Ver situação'],['home','↩️ Menu principal']]
            else:
                message='⚙️ A solicitação não foi enviada ao fornecedor. Nenhum teste foi gerado nesta tentativa e seu direito ao teste está preservado. A equipe recebeu o diagnóstico para corrigir a configuração.'
                opts=[['support:human','👤 Solicitar ajuda'],['home','↩️ Menu principal']]
            reply(c,channel,peer,message,opts,trial_id)
            notify(c,'Conferir solicitação de teste #'+str(trial_id),'Situação: '+status+'\nDiagnóstico: '+detail+'\nConfira em Testes. Não gerar novamente quando a situação estiver sem confirmação.')
            audit(c,'system','trial_'+status,trial_id)
