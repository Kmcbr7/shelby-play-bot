"""Estúdio do Bot (v2.5.0).

Personaliza textos e botões de etapas do fluxo por segmento/canal, com rascunho,
publicação, histórico de versões, rollback e simulador em banco isolado.
Quando nada está publicado, ``apply`` devolve a mensagem original sem alterações,
então o fluxo padrão permanece byte a byte idêntico.
"""
import json
import re
import secrets
import shutil
import sqlite3
import time
import uuid
from contextvars import ContextVar
from pathlib import Path

from .config import DATA, BASE_URL, DB_PATH

SCHEMA = '''
CREATE TABLE IF NOT EXISTS bot_studio_versions(
 id INTEGER PRIMARY KEY, status TEXT DEFAULT 'draft', config TEXT DEFAULT '{}',
 created REAL, author TEXT DEFAULT '', note TEXT DEFAULT '', published REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS bot_studio_versions_status ON bot_studio_versions(status);
'''

SCOPES = ['todos', 'novo', 'ativo', 'vencido', 'teste', 'whatsapp', 'telegram']
SEGMENTS = ['novo', 'ativo', 'vencido', 'teste']
VARIABLES = {
    'nome': 'Nome do cliente', 'primeiro_nome': 'Primeiro nome', 'plano': 'Plano atual',
    'vencimento': 'Vencimento', 'valor': 'Valor do pedido', 'link_area_cliente': 'Link da Área do Cliente',
    'saudacao': 'Boa madrugada/Bom dia/Boa tarde/Boa noite', 'emoji_saudacao': '🌌 madrugada / ☀️ manhã / 🌤️ tarde / 🌙 noite', 'pedido': 'Número do pedido', 'detalhes': 'Detalhes do pedido',
    'horario': 'Aviso de horário de atendimento', 'aviso_master': 'Aviso de acesso Master (vazio para clientes)',
    'situacao': 'Situação do acesso (renovação)', 'dispositivos': 'Dispositivos (renovação)',
    'chave_pix': 'Chave Pix', 'favorecido': 'Favorecido Pix', 'instituicao': 'Instituição Pix',
}
_BACK = ['home', '↩️ Menu principal']
_PLANS_BACK = ['plans', '↩️ Voltar aos planos']

# Modelos padrão apenas para exibição/edição no painel. O fluxo usa o texto original
# quando a etapa não tem personalização publicada.
STEPS = {
    'welcome': {'label': 'Boas-vindas / Menu principal', 'hideable': True,
                'text': '{emoji_saudacao} {saudacao}, {nome}!\n🤖 Sou o Shelby, assistente virtual da Shelby Systems.\n🚀 Produtos, serviços e automações com IA em um só lugar — atendimento rápido, marketing e suporte profissional.\n\n{aviso_master}Como posso ajudar?',
                'buttons': [['products', '🛍️ Produtos'], ['services', '💼 Serviços'], ['client_area', '👤 Área do Cliente'], ['support', '🛠️ Suporte']]},
    'products': {'label': 'Produtos', 'text': '🛍️ Produtos\nEscolha uma categoria:',
                 'buttons': [['apps', '📺 App TV'], ['modified_apps', '🛠️ Apps modificados'], ['ready_flows', '🔄 Fluxos prontos'], ['courses_ebooks', '🎓 Cursos e eBooks'], ['ai_prompts', '🤖 Prompts para IA'], ['scripts', '💻 Scripts'], _BACK]},
    'services': {'label': 'Serviços', 'text': '💼 Serviços\nEscolha o que você precisa:',
                 'buttons': [['tv_services', '📺 Serviços TV'], ['programming', '💻 Programação'], ['development', '🌐 Desenvolvimento'], ['web_design', '🎨 Web Design'], ['automation', '🤖 Bots e automações'], ['pc_maintenance', '🔧 Assistência Técnica'], ['other_service', '🧩 Outro serviço'], _BACK]},
    'tv_services': {'label': 'Serviços TV', 'text': '📺 Serviços TV\nEscolha uma opção:',
                    'buttons': [['trial_start', '📺 TV Live'], ['plans', '💳 Planos'], ['client_shortcut', '👤 Sou cliente'], ['support', '🛠️ Suporte ao cliente'], _BACK]},
    'about': {'label': 'Conhecer a Shelby Systems',
              'text': '✨ Conheça a Shelby Systems\n\nTrabalhamos com serviço online para TV, reunindo entretenimento em um único app.\n\n📺 O que assistir\nCanais ao vivo, esportes, filmes, séries, conteúdo infantil, documentários e muito mais.\n\n📱 Onde usar\nSmart TV, TV Box, celular, tablet e computador, conforme a compatibilidade do aplicativo.\n\n🤝 Suporte ao cliente\nTemos um grupo de suporte exclusivo para clientes.\n{horario}',
              'buttons': [_BACK]},
    'plans': {'label': 'Planos e contratação', 'text': '💳 Planos e contratação\nEscolha seu plano:',
              'buttons': [['tier:Start', '🌟 Start · 1 dispositivo'], ['tier:Premium', '💎 Premium · 1 a 2 dispositivos'], ['tier:Family', '👨‍👩‍👧‍👦 Family · 3 a 4 dispositivos'], _BACK]},
    'trial_start': {'label': 'Experimentar (teste grátis)',
                    'text': '🎁 Experimente a Shelby Systems\nEscolha seu dispositivo. A duração depende da modalidade. Um único teste gratuito por número.',
                    'buttons': [['trialdevice:tv', '📺 Smart TV'], ['trialdevice:mobile', '📱 Celular'], ['trialdevice:box', '📦 TV Box'], ['trialdevice:computer', '💻 Computador']]},
    'renew': {'label': 'Renovar acesso (cliente)',
              'text': '📺 Seu acesso Shelby Systems\n📦 Plano: {plano}\n📱 Dispositivos: {dispositivos}\n📅 Vencimento: {vencimento}\nSituação: {situacao}',
              'buttons': [['renew_current', '🔄 Renovar meu plano'], ['change_plan', '🔀 Solicitar troca de plano'], ['support:human', '🛠️ Suporte'], _BACK]},
    'payment_manual': {'label': 'Pagamento Pix (chave manual)',
                       'text': '💳 Pagamento via Pix · Pedido #{pedido}\n\n{detalhes}\n💰 Total: {valor}\n\n🔑 Chave Pix: {chave_pix}\n👤 Favorecido: {favorecido}\n🏦 Instituição: {instituicao}\n\nConfira o favorecido antes de pagar. Após pagar, toque em Enviar comprovante. A ativação depende da conferência do recebimento pela equipe.',
                       'buttons': [['proof', '📎 Enviar comprovante'], _PLANS_BACK, _BACK]},
    'proof_received': {'label': 'Comprovante recebido',
                       'text': '✅ Comprovante recebido. Seu pedido aguarda conferência do Pix. Avisaremos após confirmar o recebimento.',
                       'buttons': [_BACK]},
    'support': {'label': 'Suporte', 'text': '🛠 Suporte Shelby Systems\nComo podemos ajudar?\n{horario}',
                'buttons': [['support:access', '🔐 Problema com meu acesso'], ['support:playback', '📶 Travamentos ou conteúdo'], ['support:app', '📲 Ajuda com aplicativo'], ['support:payment', '💳 Pagamento ou pedido'], ['support:human', '🛠️ Suporte'], _BACK]},
    'support_human': {'label': 'Suporte',
                      'text': 'Descreva brevemente o que precisa por texto. Nossa equipe receberá sua solicitação.\n{horario}',
                      'buttons': [_BACK]},
    'humans': {'label': 'Solicitação registrada',
               'text': '✅ Solicitação #{pedido} registrada. Nossa equipe continuará o atendimento nesta conversa.\n{horario}',
               'buttons': []},
    'expired': {'label': 'Etapa expirada', 'text': 'Essa etapa expirou. Escolha uma opção para continuar.',
                'buttons': [['products', '🛍️ Produtos'], ['services', '💼 Serviços'], ['client_area', '👤 Área do Cliente'], ['support', '🛠️ Suporte']]},
}

# Configuração em teste (simulador). Quando definida, substitui a publicada.
_preview: ContextVar = ContextVar('studio_preview', default=None)


def init(c):
    c.executescript(SCHEMA)


_OLD_WELCOME_PITCH = '📺 Canais ao vivo, filmes, séries e esportes em um só lugar — na sua TV, celular ou computador.'
_NEW_WELCOME_PITCH = '🚀 Produtos, serviços e automações com IA em um só lugar — atendimento rápido, marketing e suporte profissional.'
_OLD_WELCOME_RE = re.compile(
    r'(?:📺\s*)?Canais\s+ao\s+vivo\s*,\s*filmes\s*,\s*s[ée]ries\s+e\s+esportes\s+'
    r'em\s+um\s+s[óo]\s+lugar\s*(?:[—–-]\s*)?'
    r'(?:na\s+sua\s+TV\s*,\s*celular\s+ou\s+computador\s*)?\.?',
    re.IGNORECASE,
)


def _fix_welcome_pitch(text):
    """Troca a frase antiga de canais em qualquer boas-vindas, preservando o resto."""
    if not isinstance(text, str):
        return text
    return _OLD_WELCOME_RE.sub(_NEW_WELCOME_PITCH, text)


def upgrade(c):
    """Atualiza a frase antiga de canais em qualquer boas-vindas já salva."""
    try:
        rows = c.execute('SELECT id,config FROM bot_studio_versions').fetchall()
    except sqlite3.OperationalError:
        return
    for row in rows:
        try:
            config = json.loads(row['config'] or '{}')
        except (TypeError, ValueError):
            continue
        welcome = (config.get('steps') or {}).get('welcome') or {}
        changed = False
        for data in welcome.values():
            if isinstance(data, dict) and isinstance(data.get('text'), str):
                fixed = _fix_welcome_pitch(data['text'])
                if fixed != data['text']:
                    data['text'] = fixed
                    changed = True
        if changed:
            c.execute('UPDATE bot_studio_versions SET config=? WHERE id=?',
                      (json.dumps(config, ensure_ascii=False), row['id']))


# ------------------------------------------------------------------ versões

def _row(r):
    if not r:
        return None
    d = dict(r)
    d['config'] = json.loads(d.get('config') or '{}')
    return d


def published(c):
    try:
        return _row(c.execute("SELECT * FROM bot_studio_versions WHERE status='published' ORDER BY id DESC LIMIT 1").fetchone())
    except sqlite3.OperationalError:
        return None


def draft(c):
    return _row(c.execute("SELECT * FROM bot_studio_versions WHERE status='draft' ORDER BY id DESC LIMIT 1").fetchone())


def history(c, limit=30):
    return [_row(r) for r in c.execute("SELECT * FROM bot_studio_versions WHERE status IN ('published','archived') ORDER BY id DESC LIMIT ?", (limit,))]


def validate(config):
    if not isinstance(config, dict):
        raise ValueError('Configuração inválida')
    steps = config.get('steps', {})
    if not isinstance(steps, dict):
        raise ValueError('Configuração inválida')
    clean = {}
    for key, scopes in steps.items():
        if key not in STEPS or not isinstance(scopes, dict):
            raise ValueError(f'Etapa desconhecida: {key}')
        for scope, data in scopes.items():
            if scope not in SCOPES or not isinstance(data, dict):
                raise ValueError(f'Segmento desconhecido: {scope}')
            text = data.get('text')
            if text is not None and (not isinstance(text, str) or len(text) > 4000):
                raise ValueError('Texto excede 4.000 caracteres')
            if isinstance(text, str) and not text.strip():
                text = None
            buttons = {}
            for aid, b in (data.get('buttons') or {}).items():
                if not isinstance(b, dict):
                    raise ValueError('Botão inválido')
                label = str(b.get('label') or '').strip()[:60]
                hidden = bool(b.get('hidden')) and bool(STEPS[key].get('hideable'))
                if label or hidden:
                    buttons[str(aid)[:100]] = {'label': label, 'hidden': hidden}
            if text is not None or buttons:
                clean.setdefault(key, {})[scope] = {'text': text, 'buttons': buttons}
    return {'steps': clean}


def save_draft(c, config, author=''):
    config = validate(config)
    current = draft(c)
    payload = json.dumps(config, ensure_ascii=False)
    if current:
        c.execute('UPDATE bot_studio_versions SET config=?,created=?,author=? WHERE id=?', (payload, time.time(), author, current['id']))
        return current['id']
    return c.execute("INSERT INTO bot_studio_versions(status,config,created,author) VALUES('draft',?,?,?)", (payload, time.time(), author)).lastrowid


def publish(c, author='', note=''):
    current = draft(c)
    if not current:
        raise ValueError('Não há rascunho para publicar')
    c.execute("UPDATE bot_studio_versions SET status='archived' WHERE status='published'")
    c.execute("UPDATE bot_studio_versions SET status='published',published=?,author=?,note=? WHERE id=?", (time.time(), author, note[:200], current['id']))
    return current['id']


def rollback(c, version_id, author=''):
    """Republica uma cópia de uma versão anterior (o histórico nunca é reescrito)."""
    old = c.execute("SELECT * FROM bot_studio_versions WHERE id=? AND status IN ('published','archived')", (version_id,)).fetchone()
    if not old:
        raise ValueError('Versão não encontrada')
    c.execute("UPDATE bot_studio_versions SET status='archived' WHERE status='published'")
    return c.execute("INSERT INTO bot_studio_versions(status,config,created,author,note,published) VALUES('published',?,?,?,?,?)",
                     (old['config'], time.time(), author, f'Restauração da versão #{version_id}', time.time())).lastrowid


def unpublish(c):
    """Volta ao fluxo padrão (arquiva a versão publicada)."""
    c.execute("UPDATE bot_studio_versions SET status='archived' WHERE status='published'")


# ------------------------------------------------------------------ aplicação

def segment_of(c, customer):
    if not customer:
        return 'novo'
    from .flow import validity
    if customer['ever_client']:
        return 'vencido' if validity(customer['expires']) is False else 'ativo'
    try:
        if c.execute('SELECT 1 FROM trials WHERE customer_id=?', (customer['id'],)).fetchone():
            return 'teste'
    except sqlite3.OperationalError:
        pass
    return 'novo'


def render(template, variables):
    return re.sub(r'\{([a-z_]+)\}', lambda m: str(variables[m.group(1)]) if m.group(1) in variables else m.group(0), template)


def base_variables(c, ctx):
    customer = ctx.get('customer')
    name = (ctx.get('name') or (customer['name'] if customer else '') or 'Cliente')
    from .flow import support_hours, greeting_parts
    from datetime import datetime
    from zoneinfo import ZoneInfo
    h = datetime.now(ZoneInfo('America/Sao_Paulo')).hour
    v = {
        'nome': name, 'primeiro_nome': name.split(' ')[0] if name.strip() else 'Cliente',
        'plano': (customer['plan'] if customer and customer['plan'] else 'A confirmar'),
        'vencimento': (customer['expires'] if customer and customer['expires'] else 'A confirmar'),
        'valor': '', 'pedido': '', 'detalhes': '',
        'link_area_cliente': BASE_URL + '/cliente',
        'saudacao': greeting_parts(h)[1], 'emoji_saudacao': greeting_parts(h)[0],
        'horario': support_hours(c),
        'aviso_master': '👑 Seu contato tem acesso Master.\n' if ctx.get('master') else '',
    }
    v.update({k: ('' if val is None else val) for k, val in (ctx.get('extra') or {}).items()})
    return v


def resolve(config, key, segment, channel):
    """Retorna (texto, botões) mesclados por prioridade segmento > canal > todos."""
    scopes = (config or {}).get('steps', {}).get(key) or {}
    text, buttons = None, {}
    for scope in ['todos', channel, segment]:  # do menos ao mais prioritário
        data = scopes.get(scope)
        if not data:
            continue
        if data.get('text'):
            text = data['text']
        for aid, b in (data.get('buttons') or {}).items():
            merged = dict(buttons.get(aid, {}))
            if b.get('label'):
                merged['label'] = b['label']
            if b.get('hidden'):
                merged['hidden'] = True
            buttons[aid] = merged
    return text, buttons


def apply(c, key, message, options, ctx):
    config = _preview.get()
    if config is None:
        pub = published(c)
        config = pub['config'] if pub else None
    if not config or key not in (config.get('steps') or {}):
        return message, options
    segment = segment_of(c, ctx.get('customer'))
    text, buttons = resolve(config, key, segment, ctx.get('channel', ''))
    if text is None and not buttons:
        return message, options
    if text is not None:
        variables = base_variables(c, ctx)
        if key == 'welcome':
            text = _fix_welcome_pitch(text)
            if text.lstrip().startswith('👋'):
                # Versões publicadas antes da v2.5.1 usavam a mãozinha fixa.
                text = '{emoji_saudacao}' + text.lstrip()[1:]
        message = render(text, variables)
    if buttons and options:
        new = []
        for opt in options:
            b = buttons.get(opt[0])
            if b and b.get('hidden') and STEPS[key].get('hideable'):
                continue
            new.append([opt[0], b['label']] if b and b.get('label') else opt)
        options = new
    return message, options


# ------------------------------------------------------------------ simulador

SANDBOX = DATA / 'studio_sandbox'
_SECRET = re.compile(r'(token|secret|password|senha|api|cert|_key$|^support_ai_key|webhook|trial_url_|welcome:|support_msg:|own_key)', re.I)
DEMO_SETTINGS = {'payment_provider': 'manual', 'support_ai_enabled': 'false', 'master_enabled': 'false',
                 'master_whatsapp_phones': '', 'master_telegram_ids': '', 'admin_telegram_peer': '',
                 'pix_key': 'demo@shelbyplay.simulacao', 'pix_name': 'Shelby Systems (simulação)', 'pix_bank': 'Banco Demonstração'}


def _sandbox_path(sid):
    if not re.fullmatch(r'[a-f0-9]{32}', sid or ''):
        raise ValueError('Sessão de simulação inválida')
    return SANDBOX / (sid + '.db')


def sandbox_connect(sid):
    conn = sqlite3.connect(_sandbox_path(sid), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def create_sandbox(segment='novo', channel='whatsapp', name='Cliente Teste'):
    """Cria um banco SQLite isolado com esquema, planos, apps e configurações não secretas."""
    if segment not in SEGMENTS or channel not in ('whatsapp', 'telegram'):
        raise ValueError('Segmento ou canal inválido')
    SANDBOX.mkdir(parents=True, exist_ok=True)
    # Limpa sandboxes com mais de 6 horas.
    for f in SANDBOX.glob('*.db'):
        if time.time() - f.stat().st_mtime > 6 * 3600:
            f.unlink(missing_ok=True)
    sid = secrets.token_hex(16)
    src = sqlite3.connect(DB_PATH, timeout=30)
    src.row_factory = sqlite3.Row
    dst = sandbox_connect(sid)
    try:
        for r in src.execute("SELECT sql FROM sqlite_master WHERE type IN ('table','index') AND sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"):
            dst.execute(r['sql'])
        for table in ('plans', 'apps', 'channel_controls'):
            rows = src.execute(f'SELECT * FROM {table}').fetchall()
            if rows:
                cols = rows[0].keys()
                dst.executemany(f'INSERT INTO {table}({",".join(cols)}) VALUES({",".join("?" * len(cols))})', [tuple(r) for r in rows])
        for r in src.execute('SELECT key,value FROM settings'):
            if not _SECRET.search(r['key']):
                dst.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (r['key'], r['value']))
        for k, v in DEMO_SETTINGS.items():
            dst.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (k, v))
        phone = '5562900000000'
        ever = 1 if segment in ('ativo', 'vencido') else 0
        expires = {'ativo': '31/12/2099', 'vencido': '01/01/2020'}.get(segment, '')
        cid = dst.execute("INSERT INTO customers(phone,name,contact_phone,ever_client,plan,expires,devices) VALUES(?,?,?,?,?,?,1)",
                          (phone, name, phone, ever, 'Start' if ever else '', expires)).lastrowid
        if segment == 'teste':
            dst.execute("INSERT INTO trials(customer_id,kind,status,expires,created) VALUES(?,?,?,?,?)", (cid, 'demo', 'generated', '01/01/2020', time.time()))
        peer = (phone + '@c.us') if channel == 'whatsapp' else '900000001'
        dst.execute('INSERT INTO identities(channel,peer,customer_id) VALUES(?,?,?)', (channel, peer, cid))
        dst.execute("INSERT OR REPLACE INTO settings VALUES('studio_sim_meta',?)", (json.dumps({'segment': segment, 'channel': channel, 'peer': peer, 'name': name, 'phone': phone}),))
        dst.commit()
    finally:
        src.close()
        dst.close()
    return sid


def simulate(sid, text='', action='', config=None):
    """Executa o fluxo real contra o banco isolado. Nenhuma mensagem real é enviada."""
    from .flow import handle
    from .db import setting
    path = _sandbox_path(sid)
    if not path.exists():
        raise ValueError('Simulação expirada. Reinicie.')
    if config is None:
        from .db import db
        with db() as main:
            pub = published(main)
        config = pub['config'] if pub else {}
    conn = sandbox_connect(sid)
    token = _preview.set(config)
    try:
        meta = json.loads(setting(conn, 'studio_sim_meta', '{}'))
        last = conn.execute('SELECT coalesce(max(id),0) FROM outbox').fetchone()[0]
        event = {'channel': meta['channel'], 'peer': meta['peer'], 'event_id': uuid.uuid4().hex, 'name': meta['name'],
                 'text': text[:4000], 'action': action[:100], 'username': '', 'attachment': '', 'connection_id': 0,
                 'verified_phone': meta['phone'] if meta['channel'] == 'whatsapp' else None}
        handle(conn, event)  # resultado (tarefas em segundo plano) é ignorado de propósito
        rows = conn.execute('SELECT payload FROM outbox WHERE id>? ORDER BY id', (last,)).fetchall()
        conn.execute("UPDATE outbox SET status='simulated' WHERE id>?", (last,))
        conn.commit()
        out = []
        for r in rows:
            p = json.loads(r['payload'])
            if p.get('media'):
                out.append({'text': '🖼️ [Imagem de boas-vindas]', 'options': []})
            elif p.get('text') or p.get('options'):
                out.append({'text': p.get('text', ''), 'options': p.get('options', [])})
        paused = conn.execute('SELECT paused FROM conversations WHERE peer=?', (meta['peer'],)).fetchone()
        return {'messages': out, 'paused': bool(paused and paused['paused']), 'segment': meta['segment'], 'channel': meta['channel']}
    finally:
        _preview.reset(token)
        conn.close()


def drop_sandbox(sid):
    try:
        _sandbox_path(sid).unlink(missing_ok=True)
    except ValueError:
        pass


# ------------------------------------------------------------------ rotas

def register(app, require_admin):
    from fastapi import Depends, HTTPException
    from .db import db, audit

    def catalog():
        return {'steps': STEPS, 'scopes': SCOPES, 'segments': SEGMENTS, 'variables': VARIABLES}

    @app.get('/api/studio')
    def studio_get(s=Depends(require_admin)):
        with db() as c:
            return {**catalog(), 'draft': draft(c), 'published': published(c), 'history': history(c)}

    @app.put('/api/studio/draft')
    def studio_draft(body: dict, s=Depends(require_admin)):
        try:
            with db() as c:
                vid = save_draft(c, body.get('config') or {}, str(s['admin_id']))
                audit(c, str(s['admin_id']), 'studio_draft', vid)
                return {'ok': True, 'id': vid}
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/studio/publish')
    def studio_publish(body: dict, s=Depends(require_admin)):
        try:
            with db() as c:
                vid = publish(c, str(s['admin_id']), str(body.get('note') or ''))
                audit(c, str(s['admin_id']), 'studio_publish', vid)
                return {'ok': True, 'id': vid}
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/studio/rollback/{version_id}')
    def studio_rollback(version_id: int, s=Depends(require_admin)):
        try:
            with db() as c:
                vid = rollback(c, version_id, str(s['admin_id']))
                audit(c, str(s['admin_id']), 'studio_rollback', f'{version_id}->{vid}')
                return {'ok': True, 'id': vid}
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @app.post('/api/studio/unpublish')
    def studio_unpublish(s=Depends(require_admin)):
        with db() as c:
            unpublish(c)
            audit(c, str(s['admin_id']), 'studio_unpublish', '')
        return {'ok': True}

    @app.post('/api/studio/sim/start')
    def sim_start(body: dict, s=Depends(require_admin)):
        try:
            sid = create_sandbox(str(body.get('segment') or 'novo'), str(body.get('channel') or 'whatsapp'), str(body.get('name') or 'Cliente Teste')[:60])
            config = validate(body['config']) if body.get('config') else None
            return {'session': sid, **simulate(sid, text='oi', config=config)}
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/studio/sim/{sid}/send')
    def sim_send(sid: str, body: dict, s=Depends(require_admin)):
        try:
            config = validate(body['config']) if body.get('config') else None
            return simulate(sid, str(body.get('text') or ''), str(body.get('action') or ''), config)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.post('/api/studio/sim/{sid}/end')
    def sim_end(sid: str, s=Depends(require_admin)):
        drop_sandbox(sid)
        return {'ok': True}
