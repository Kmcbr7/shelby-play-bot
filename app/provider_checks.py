"""Validação local compartilhada com a geração. Nenhuma função faz requisições."""
import os
import re
import ssl
from urllib.parse import urlparse
import httpx
from cryptography.fernet import InvalidToken
from .security import decrypt
from .db import setting

FIELDS=['success_regex','user_field','password_field','message_field','expiry_field','expiry_regex','expiry_format']
ERRORS={
 'provider_invalid_plan':('Fornecedor recusou o ID do plano','Confira o link desta modalidade. Se for idêntico ao fornecido, o fornecedor precisa verificar o plano associado; alterar Texto/JSON não corrige essa recusa.'),
 'missing_link':('Link ausente','Cole o link da modalidade em Testes e salve.'),
 'missing_encryption_key':('Chave de criptografia ausente','Preserve/restaure a ENCRYPTION_KEY original no ambiente da API. Não gere outra chave para corrigir links existentes.'),
 'link_decryption_failed':('Não foi possível ler o link salvo','O valor criptografado não pôde ser lido com a chave atual. Preserve a ENCRYPTION_KEY; restaure a chave original ou recadastre somente o link afetado.'),
 'invalid_endpoint':('Endereço incompatível','Recopie a URL HTTPS de geração da modalidade no fornecedor, sem textos, espaços ou quebras de linha.'),
 'invalid_method':('Método HTTP inválido','Em Configurações → Fornecedor, selecione GET ou POST conforme o fornecedor.'),
 'invalid_format':('Formato de resposta inválido','Em Configurações → Fornecedor, selecione Texto ou JSON conforme o retorno do fornecedor.'),
 'missing_success_pattern':('Reconhecimento de sucesso vazio','Configure o padrão de usuário em Configurações → Fornecedor. Para a mensagem de exemplo, use o padrão de texto sugerido no guia.'),
 'invalid_success_regex':('Padrão de usuário inválido','Corrija a expressão de sucesso em Configurações → Fornecedor.'),
 'invalid_expiry_regex':('Padrão de vencimento inválido','Use uma expressão com um grupo de captura para a data, ou deixe vazio se a resposta não contém vencimento.'),
 'missing_json_fields':('Campos JSON incompletos','Informe os nomes dos campos de usuário e senha do retorno JSON.'),
 'http_client_configuration':('Falha ao iniciar comunicação HTTP','Confira certificados TLS, proxy e dependências do serviço API. A requisição ainda não foi iniciada.'),
 'http_tls_configuration':('Certificado ou arquivo TLS local indisponível','Confira os certificados do contêiner e eventuais caminhos SSL_CERT_FILE/SSL_CERT_DIR no ambiente da API. Não altere a ENCRYPTION_KEY para corrigir TLS.'),
 'http_missing_dependency':('Dependência HTTP ausente','Confira as dependências da imagem da API, inclusive suporte ao tipo de proxy configurado. A requisição não foi iniciada.'),
 'http_proxy_or_tls_configuration':('Configuração local de proxy ou TLS inválida','Confira HTTP_PROXY, HTTPS_PROXY, ALL_PROXY e configuração TLS da API. Não compartilhe valores dessas variáveis em prints.'),
 'preflight':('Configuração local não validada','Abra o diagnóstico local para identificar a etapa. Este código genérico pertence a uma tentativa anterior.'),
}

class PreflightError(ValueError):
    def __init__(self,code):
        self.code=code
        super().__init__(code)

def load_config(c):
    return ({k:setting(c,'provider_'+k) for k in FIELDS},setting(c,'provider_response'),setting(c,'provider_method','GET'))

def validate_config(cfg,mode,method):
    if method not in ['GET','POST']:raise PreflightError('invalid_method')
    if mode not in ['text','json']:raise PreflightError('invalid_format')
    if mode=='text':
        if not cfg['success_regex']:raise PreflightError('missing_success_pattern')
        try:re.compile(cfg['success_regex'],re.I)
        except re.error:raise PreflightError('invalid_success_regex') from None
        if cfg['expiry_regex']:
            try:
                if re.compile(cfg['expiry_regex'],re.I).groups<1:raise PreflightError('invalid_expiry_regex')
            except re.error:raise PreflightError('invalid_expiry_regex') from None
    elif not cfg['user_field'] or not cfg['password_field']:
        raise PreflightError('missing_json_fields')

def read_link(secret):
    if not secret:raise PreflightError('missing_link')
    if not os.getenv('ENCRYPTION_KEY'):raise PreflightError('missing_encryption_key')
    try:url=decrypt(secret).strip()
    except (InvalidToken,ValueError,TypeError):raise PreflightError('link_decryption_failed') from None
    try:
        p=urlparse(url)
        if p.scheme!='https' or p.hostname!='prpainel.online' or not p.path.startswith('/api/chatbot/') or re.search(r'\s',url) or p.username or p.password:
            raise PreflightError('invalid_endpoint')
        httpx.URL(url)
    except (ValueError,httpx.InvalidURL):raise PreflightError('invalid_endpoint') from None
    return url

def prepare(secret,cfg,mode,method):
    url=read_link(secret)
    validate_config(cfg,mode,method)
    return url

def explanation(code):
    title,hint=ERRORS.get(code,('Requer conferência','Consulte o histórico da tentativa.'))
    return {'code':code,'title':title,'hint':hint}

def runtime_error_code(exc):
    if isinstance(exc,(FileNotFoundError,ssl.SSLError)):return 'http_tls_configuration'
    if isinstance(exc,ImportError):return 'http_missing_dependency'
    if isinstance(exc,ValueError):return 'http_proxy_or_tls_configuration'
    return 'http_client_configuration'

def local_diagnostics(c,catalog):
    cfg,mode,method=load_config(c)
    config_error=None
    try:validate_config(cfg,mode,method)
    except PreflightError as exc:config_error=explanation(exc.code)
    runtime_error=None
    try:
        # Construir e fechar o cliente valida proxy/TLS localmente. Não há request().
        with httpx.Client(timeout=30,follow_redirects=False):pass
    except Exception as exc:runtime_error=explanation(runtime_error_code(exc))
    modalities=[]
    for item in catalog:
        secret=setting(c,'trial_url_'+item['id'])
        problem=None
        try:read_link(secret)
        except PreflightError as exc:problem=explanation(exc.code)
        modalities.append({'id':item['id'],'title':item['title'],'configured':bool(secret),'link_ok':problem is None,'ready':not(problem or config_error or runtime_error),'problem':problem or config_error or runtime_error})
    return {'scope':'local_only','external_request_sent':False,'public_enabled':setting(c,'trials_enabled')=='true','master_enabled':setting(c,'master_enabled')=='true','method':method if method in ['GET','POST'] else 'invalid','format':mode if mode in ['text','json'] else 'invalid','config_error':config_error,'runtime_error':runtime_error,'modalities':modalities,'ready':any(m['ready'] for m in modalities)}


def supplier_error(body):
    import json
    if isinstance(body,str):
        try:body=json.loads(body)
        except ValueError:return None
    if isinstance(body,dict) and isinstance(body.get('reply'),str):
        if body['reply'].strip().rstrip('.!').casefold()=='id do plano inválido':return 'provider_invalid_plan'
    return None
