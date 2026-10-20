"""IA opcional; nunca altera pagamentos, licenças ou testes."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo
import httpx
from .db import db, setting, queue
from .security import decrypt
from .notifications import handoff

def assist(channel,peer,job,question):
    answer='ENCAMINHAR_HUMANO'
    with db() as c:
        conv=c.execute('SELECT * FROM conversations WHERE channel=? AND peer=?',(channel,peer)).fetchone()
        if not conv or conv['paused']:
            return
        state=json.loads(conv['state'])
        if state.get('ai_job')!=job:
            return
        identity=c.execute('SELECT customer_id FROM identities WHERE channel=? AND peer=?',(channel,peer)).fetchone()
        customer=c.execute('SELECT * FROM customers WHERE id=?',(identity['customer_id'],)).fetchone() if identity else None
        key=setting(c,'support_ai_key')
        model=setting(c,'support_ai_model','gpt-4.1-mini')
        instructions=setting(c,'support_ai_instructions')
        usage_key='ai_usage:'+datetime.now(ZoneInfo('America/Sao_Paulo')).date().isoformat()+':'+str(customer['id'] if customer else peer)
        used=int(setting(c,usage_key,'0'))
        limit=int(setting(c,'support_ai_daily_limit','20'))
        allowed=bool(key) and setting(c,'support_ai_enabled')=='true' and used<limit
        if allowed:
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(usage_key,str(used+1)))
        apps=[dict(r) for r in c.execute('SELECT name,brands,instructions FROM apps WHERE active=1')]
    if allowed:
        try:
            system='Você é Shelby, suporte da Shelby Play. Responda em português, breve. Use só as instruções cadastradas. Não solicite fotos, áudio ou senhas. Não invente dados, não confirme pagamentos e não gere testes. Não mencione nomes técnicos do serviço. Se precisar de ação administrativa ou não tiver instrução suficiente, responda somente ENCAMINHAR_HUMANO.\n'+instructions+'\nApps cadastrados: '+json.dumps(apps,ensure_ascii=False)[:5000]
            with httpx.Client(timeout=25) as client:
                r=client.post('https://api.openai.com/v1/chat/completions',headers={'Authorization':'Bearer '+decrypt(key)},json={'model':model,'messages':[{'role':'system','content':system},{'role':'user','content':question}],'max_completion_tokens':500})
                r.raise_for_status()
                answer=r.json()['choices'][0]['message']['content'][:3000] or 'ENCAMINHAR_HUMANO'
        except Exception:
            answer='ENCAMINHAR_HUMANO'
    with db() as c:
        conv=c.execute('SELECT * FROM conversations WHERE channel=? AND peer=?',(channel,peer)).fetchone()
        state=json.loads(conv['state']) if conv else {}
        if not conv or conv['paused'] or state.get('ai_job')!=job or state.get('await')!='ai_pending':
            return
        state.pop('ai_job',None)
        if 'ENCAMINHAR_HUMANO' in answer:
            state.pop('await',None)
            handoff(c,channel,peer,customer,'Suporte após IA',question)
            options=[]
            text='Sua solicitação foi encaminhada à nossa equipe. O atendimento automático está pausado nesta conversa. Aguarde nosso retorno.'
        else:
            state['await']='support_problem'
            options=[['access_ok','✅ Resolvido'],['support:human','👤 Falar com atendente'],['home','↩️ Menu principal']]
            text=answer+'\n\nSe continuar com dificuldade, descreva o resultado ou solicite um atendente.'
        state['options']=options
        c.execute('UPDATE conversations SET state=? WHERE channel=? AND peer=?',(json.dumps(state,ensure_ascii=False),channel,peer))
        queue(c,channel,peer,text,options)
