"""Retornos HTTP privados. Ler/analisar nunca chama o fornecedor nem entrega acesso."""
import json
import re
import time
from fastapi import Depends,HTTPException
from fastapi.responses import JSONResponse
from cryptography.fernet import InvalidToken
from .db import db,audit
from .security import encrypt,decrypt
from .provider_checks import load_config,supplier_error,explanation

MAX_BYTES=100000
RETENTION=7*86400
SCHEMA='''CREATE TABLE IF NOT EXISTS provider_returns(
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, trial_id INTEGER NOT NULL,
 attempt_id INTEGER, http_status INTEGER NOT NULL, media_type TEXT NOT NULL,
 byte_count INTEGER NOT NULL, truncated INTEGER NOT NULL DEFAULT 0,
 body TEXT NOT NULL, created REAL NOT NULL);
 CREATE INDEX IF NOT EXISTS provider_returns_trial ON provider_returns(source,trial_id,attempt_id);'''

def purge(c):
    c.execute('DELETE FROM provider_returns WHERE created<?',(time.time()-RETENTION,))
    c.execute('DELETE FROM provider_returns WHERE id NOT IN (SELECT id FROM provider_returns ORDER BY id DESC LIMIT 100)')

def capture(response,trial_id,master,attempt_id):
    raw=response.content
    body=response.text if len(raw)<=MAX_BYTES else raw[:MAX_BYTES].decode('utf-8',errors='replace')
    # URLs de geração não são necessárias para analisar o corpo.
    body=re.sub(r'https?://prpainel\.online/api/chatbot/[^\s<>"\x27]+','[link interno omitido]',body,flags=re.I)
    content_type=response.headers.get('content-type','').split(';',1)[0].strip().lower()
    media=content_type if content_type in ['application/json','text/plain','text/html','application/octet-stream'] else 'outro'
    with db() as c:
        c.execute('INSERT INTO provider_returns(source,trial_id,attempt_id,http_status,media_type,byte_count,truncated,body,created) VALUES(?,?,?,?,?,?,?,?,?)',('master' if master else 'client',trial_id,attempt_id,response.status_code,media,len(raw),int(len(raw)>MAX_BYTES),encrypt(body),time.time()))
        purge(c)

KNOWN={'reply','data','result','response','message','text','content','body','username','password','user','pass','usuario','senha','expires_at','expiration','expires','status','success','error','errors','detail','code','msg','payload'}
def structure(value,depth=0):
    if depth>=4:return 'profundidade limitada'
    if isinstance(value,dict):return {k if k in KNOWN else '[campo '+str(i+1)+']':structure(v,depth+1) for i,(k,v) in enumerate(list(value.items())[:25])}
    if isinstance(value,list):return [structure(v,depth+1) for v in value[:2]]
    if isinstance(value,bool):return 'boolean'
    if isinstance(value,(int,float)):return 'number'
    if value is None:return 'null'
    return 'string'

def inspect_body(body,mode,cfg,truncated=False,http_status=200):
    parsed=None
    try:parsed=json.loads(body)
    except (ValueError,TypeError):pass
    result={'detected':'json' if parsed is not None else 'html' if re.search(r'<(?:html|body|div|br|p)\b',body,re.I) else 'text','structure':structure(parsed) if parsed is not None else None,'recognized':False,'truncated':bool(truncated)}
    if not truncated and 200<=http_status<300:
        from .provider import parse_response
        try:
            # Simula exatamente o leitor, sem alterar configuração ou disparar geração.
            raw=json.loads(body) if mode=='json' else body
            parse_response(raw,mode,cfg)
            result['recognized']=True
        except (ValueError,TypeError,KeyError,IndexError,re.error):pass
    result['suggestion']=('Retorno reconhecido na configuração atual. Esta análise não enviou dados ao chat.' if result['recognized'] else 'Retorno incompleto; confira o fornecedor.' if truncated else 'O corpo parece JSON, mas o leitor está configurado como Texto. Confira a estrutura antes de alterar os campos.' if result['detected']=='json' and mode=='text' else 'Retorno não reconhecido. Confira formato, campos e eventual mensagem de erro na visualização privada.')
    code=supplier_error(body)
    result['provider_error']=code
    if code:result['suggestion']=explanation(code)['title']+'. '+explanation(code)['hint']
    elif not 200<=http_status<300:result['suggestion']='O fornecedor respondeu HTTP '+str(http_status)+'. Confira a mensagem de erro; alterar o formato do leitor não corrige uma recusa HTTP.'
    return result

def register(app,require_admin):
    def get_row(c,return_id):
        purge(c)
        row=c.execute('SELECT * FROM provider_returns WHERE id=?',(return_id,)).fetchone()
        if not row:raise HTTPException(404,'Retorno indisponível ou expirado. Tentativas antigas não possuem captura retroativa.')
        return row
    def read_body(row):
        try:return decrypt(row['body'])
        except (InvalidToken,ValueError,TypeError):raise HTTPException(409,'Não foi possível ler o retorno com a chave atual. Preserve a ENCRYPTION_KEY original.') from None
    @app.post('/api/config/provider-returns/{return_id}/analyze')
    def analyze(return_id:int,s=Depends(require_admin)):
        with db() as c:
            row=get_row(c,return_id);cfg,mode,_=load_config(c)
            result=inspect_body(read_body(row),mode,cfg,row['truncated'],row['http_status'])
            result.update(id=row['id'],http_status=row['http_status'],media_type=row['media_type'],byte_count=row['byte_count'])
            audit(c,str(s['admin_id']),'provider_return_analyzed',return_id)
        return JSONResponse(result,headers={'Cache-Control':'no-store'})
    @app.post('/api/config/provider-returns/{return_id}/reveal')
    def reveal(return_id:int,s=Depends(require_admin)):
        with db() as c:
            row=get_row(c,return_id);body=read_body(row)
            audit(c,str(s['admin_id']),'provider_return_revealed',return_id)
        return JSONResponse({'body':body},headers={'Cache-Control':'no-store'})
    @app.delete('/api/config/provider-returns/{return_id}')
    def remove(return_id:int,s=Depends(require_admin)):
        with db() as c:
            get_row(c,return_id)
            c.execute('DELETE FROM provider_returns WHERE id=?',(return_id,))
            audit(c,str(s['admin_id']),'provider_return_removed',return_id)
        return {'ok':True}
