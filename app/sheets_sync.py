"""Sincronização segura Shelby -> planilha Google (backup/consulta).

O Shelby continua sendo a fonte principal. A planilha recebe somente uma
fotografia operacional por ID, via Apps Script instalado pelo dono na
planilha. Nunca são enviados senha, token, sessão, chave, QR/código Pix,
comprovante, acesso do cliente ou conteúdo de entrega.
"""
import hashlib
import json
import re
import secrets
import time
from datetime import datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse

from .db import audit, db, setting
from .security import decrypt, encrypt

TZ = ZoneInfo('America/Sao_Paulo')
INTERVAL_SECONDS = 15 * 60
BATCH_ROWS = 400
MAX_ATTEMPTS = 8
RETRY_SECONDS = (60, 300, 900, 1800, 3600, 7200, 14400)
SCHEMA = '''
CREATE TABLE IF NOT EXISTS sheets_sync_jobs(
  id INTEGER PRIMARY KEY, status TEXT DEFAULT 'pending', attempts INTEGER DEFAULT 0,
  next_attempt REAL DEFAULT 0, created REAL, started REAL DEFAULT 0,
  finished REAL DEFAULT 0, error TEXT DEFAULT '', counts TEXT DEFAULT '{}');
CREATE INDEX IF NOT EXISTS sheets_sync_jobs_due
  ON sheets_sync_jobs(status, next_attempt, id);
'''
TABS = ('Clientes', 'Interessados', 'Pedidos', 'Assinaturas',
        'Robôs e grupos', 'Shelby Coins', 'Suporte', 'Marketing', 'Financeiro')


def ensure_schema(c):
    c.executescript(SCHEMA)


def _exists(c, table):
    return bool(c.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def _cols(c, table):
    return {r[1] for r in c.execute(f'PRAGMA table_info({table})')} if _exists(c, table) else set()


def _date(value):
    try:
        ts = float(value or 0)
    except (TypeError, ValueError):
        return str(value or '')[:40]
    return datetime.fromtimestamp(ts, TZ).strftime('%d/%m/%Y %H:%M') if ts else ''


def _money(cents):
    try:
        return round(int(cents or 0) / 100, 2)
    except (TypeError, ValueError):
        return 0


def _safe(value):
    if value is None:
        return ''
    if isinstance(value, (int, float)):
        return value
    text = str(value).replace('\x00', '').strip()[:500]
    # Evita que nome/grupo vire fórmula ao abrir no Google Sheets.
    if text[:1] in ('=', '+', '-', '@'):
        text = "'" + text
    return text


def _row(values):
    return [_safe(v) for v in values]


def _master_ids(c):
    try:
        from .master import master_customer_ids
        return master_customer_ids(c)
    except Exception:
        return set()


def build_snapshot(c):
    """Monta as abas sem selecionar nenhum campo secreto/de entrega."""
    ensure_schema(c)
    masters = _master_ids(c)
    customers = [dict(r) for r in c.execute('SELECT * FROM customers ORDER BY id')
                 if r['id'] not in masters]
    by_id = {r['id']: r for r in customers}
    interests = {}
    if _exists(c, 'customer_interests'):
        for r in c.execute('SELECT customer_id,interest FROM customer_interests ORDER BY interest'):
            interests.setdefault(r['customer_id'], []).append(r['interest'])
    channels = {}
    for r in c.execute('SELECT customer_id,channel FROM identities ORDER BY channel'):
        channels.setdefault(r['customer_id'], set()).add(r['channel'])

    def person(r, client):
        return _row([
            f"cliente:{r['id']}", r['id'], r.get('name'), r.get('email'),
            r.get('contact_phone') or r.get('phone'), r.get('telegram_username'),
            ', '.join(sorted(channels.get(r['id'], []))),
            ', '.join(interests.get(r['id'], [])),
            r.get('plan') if client else '', r.get('expires') if client else '',
            r.get('devices') if client else '',
            'Sim' if r.get('blocked') else 'Não',
            'Sim' if r.get('archived') else 'Não', _date(r.get('first_seen'))])

    headers_person = ['ID', 'ID Shelby', 'Nome', 'E-mail', 'Telefone', 'Telegram',
                      'Canais', 'Interesses', 'Plano TV', 'Validade TV', 'Aparelhos',
                      'Bloqueado', 'Arquivado', 'Primeiro contato']
    snapshot = {
        'Clientes': (headers_person, [person(r, True) for r in customers if r.get('ever_client')]),
        'Interessados': (headers_person, [person(r, False) for r in customers if not r.get('ever_client')]),
    }

    delivery_status = {}
    if _exists(c, 'deliveries'):
        delivery_status = {r['order_id']: r['status'] for r in
                           c.execute('SELECT order_id,status FROM deliveries')}
    orders = []
    finance = []
    latest_pix = {}
    if _exists(c, 'pix_charges'):
        for r in c.execute('SELECT order_id,provider,status,paid_amount,created,paid_at '
                           'FROM pix_charges ORDER BY id'):
            latest_pix[r['order_id']] = dict(r)
    for r in c.execute('''SELECT o.id,o.customer_id,o.channel,o.purpose,o.amount,o.status,
                          o.created,o.archived,p.service,p.tier,p.devices,p.days,a.name app_name
                          FROM orders o LEFT JOIN plans p ON p.id=o.plan_id
                          LEFT JOIN apps a ON a.id=o.app_id ORDER BY o.id'''):
        if r['customer_id'] in masters:
            continue
        customer = by_id.get(r['customer_id'], {})
        item = r['app_name'] or ' '.join(x for x in (r['service'], r['tier']) if x) or r['purpose']
        orders.append(_row([f"pedido:{r['id']}", r['id'], r['customer_id'], customer.get('name'),
                            item, r['purpose'], r['channel'], _money(r['amount']), r['status'],
                            delivery_status.get(r['id'], ''), _date(r['created']),
                            'Sim' if r['archived'] else 'Não']))
        pix = latest_pix.get(r['id'], {})
        finance.append(_row([f"pedido:{r['id']}", r['id'], r['customer_id'], customer.get('name'),
                             item, _money(r['amount']), r['status'], pix.get('provider'),
                             pix.get('status'), _money(pix.get('paid_amount')),
                             _date(r['created']), _date(pix.get('paid_at'))]))
    snapshot['Pedidos'] = (['ID', 'ID Shelby', 'ID cliente', 'Cliente', 'Item', 'Tipo', 'Canal',
                            'Valor (R$)', 'Status', 'Status da entrega', 'Criado em', 'Arquivado'], orders)
    snapshot['Financeiro'] = (['ID', 'ID pedido', 'ID cliente', 'Cliente', 'Item', 'Valor (R$)',
                               'Status do pedido', 'Meio Pix', 'Status Pix', 'Valor pago (R$)',
                               'Criado em', 'Pago em'], finance)

    subscriptions = []
    for r in customers:
        if r.get('ever_client') and (r.get('plan') or r.get('expires')):
            subscriptions.append(_row([f"tv:{r['id']}", 'TV', r['id'], r.get('name'), r.get('plan'),
                                       'ativo/registrado', '', r.get('expires'), r.get('devices'), '']))
    if _exists(c, 'robot_subscriptions'):
        for r in c.execute('''SELECT s.id,s.customer_id,s.status,s.starts_at,s.expires_at,s.updated,
                              p.name plan_name FROM robot_subscriptions s
                              LEFT JOIN robot_plans p ON p.id=s.plan_id ORDER BY s.id'''):
            if r['customer_id'] in masters:
                continue
            subscriptions.append(_row([f"robos:{r['id']}", 'Robôs para grupos', r['customer_id'],
                                       by_id.get(r['customer_id'], {}).get('name'), r['plan_name'],
                                       r['status'], _date(r['starts_at']), _date(r['expires_at']), '',
                                       _date(r['updated'])]))
    snapshot['Assinaturas'] = (['ID', 'Tipo', 'ID cliente', 'Cliente', 'Plano', 'Status', 'Início',
                                'Validade', 'Aparelhos', 'Atualizado em'], subscriptions)

    robots = []
    if _exists(c, 'service_accounts'):
        ownership = {}
        if _exists(c, 'robot_ownership'):
            ownership = {r['account_id']: r['customer_id'] for r in
                         c.execute('SELECT account_id,customer_id FROM robot_ownership')}
        group_names = {}
        if _exists(c, 'marketing_groups'):
            group_names = {(r['account_id'], r['peer']): r['name'] for r in
                           c.execute('SELECT account_id,peer,name FROM marketing_groups')}
        groups = {}
        if _exists(c, 'robot_groups'):
            for r in c.execute('SELECT account_id,peer,protected,updated FROM robot_groups ORDER BY account_id,peer'):
                groups.setdefault(r['account_id'], []).append(dict(r))
        for r in c.execute("SELECT id,name,channel,purpose,enabled,status,updated FROM service_accounts "
                           "WHERE purpose IN ('robot','group_robot','robots') OR id IN "
                           "(SELECT account_id FROM robot_ownership) ORDER BY id"):
            owner = ownership.get(r['id'])
            if owner in masters:
                continue
            account_groups = groups.get(r['id'], [])
            if not account_groups:
                robots.append(_row([f"robo:{r['id']}", r['id'], r['name'], r['channel'], owner,
                                    by_id.get(owner, {}).get('name'), 'Sim' if r['enabled'] else 'Não',
                                    r['status'], '', '', '', _date(r['updated'])]))
            for g in account_groups:
                digest = hashlib.sha256(str(g['peer']).encode()).hexdigest()[:16]
                robots.append(_row([f"robo-grupo:{r['id']}:{digest}", r['id'], r['name'], r['channel'],
                                    owner, by_id.get(owner, {}).get('name'),
                                    'Sim' if r['enabled'] else 'Não', r['status'], g['peer'],
                                    group_names.get((r['id'], g['peer']), ''),
                                    'Sim' if g['protected'] else 'Não', _date(g['updated'])]))
    snapshot['Robôs e grupos'] = (['ID', 'ID robô', 'Robô', 'Canal', 'ID cliente', 'Cliente', 'Ligado',
                                   'Status', 'ID do grupo', 'Grupo', 'Protegido', 'Atualizado em'], robots)

    coins = []
    if _exists(c, 'robot_credits'):
        for r in c.execute('SELECT customer_id,balance,updated FROM robot_credits ORDER BY customer_id'):
            if r['customer_id'] not in masters:
                coins.append(_row([f"saldo:{r['customer_id']}", 'Saldo', r['customer_id'],
                                   by_id.get(r['customer_id'], {}).get('name'), r['balance'], '',
                                   _date(r['updated'])]))
    if _exists(c, 'robot_credit_ledger'):
        for r in c.execute('SELECT id,customer_id,delta,reason,created FROM robot_credit_ledger ORDER BY id'):
            if r['customer_id'] not in masters:
                coins.append(_row([f"movimento:{r['id']}", 'Movimento', r['customer_id'],
                                   by_id.get(r['customer_id'], {}).get('name'), '', r['delta'],
                                   _date(r['created']), r['reason']]))
    snapshot['Shelby Coins'] = (['ID', 'Tipo', 'ID cliente', 'Cliente', 'Saldo', 'Movimento',
                                 'Data', 'Motivo'], coins)

    support = []
    ticket_cols = _cols(c, 'tickets')
    origin = 'origin' if 'origin' in ticket_cols else "''"
    for r in c.execute(f'SELECT id,customer_id,channel,category,status,created,assumed,{origin} origin '
                       'FROM tickets ORDER BY id'):
        if r['customer_id'] in masters:
            continue
        support.append(_row([f"chamado:{r['id']}", r['id'], r['customer_id'],
                             by_id.get(r['customer_id'], {}).get('name'), r['channel'], r['origin'],
                             r['category'], r['status'], 'Sim' if r['assumed'] else 'Não',
                             _date(r['created'])]))
    snapshot['Suporte'] = (['ID', 'ID Shelby', 'ID cliente', 'Cliente', 'Canal', 'Origem',
                            'Categoria', 'Status', 'Assumido', 'Criado em'], support)

    marketing = []
    if _exists(c, 'marketing_consents'):
        for r in c.execute('SELECT customer_id,channel,status,source,updated FROM marketing_consents '
                           'ORDER BY customer_id,channel'):
            if r['customer_id'] not in masters:
                marketing.append(_row([f"consentimento:{r['customer_id']}:{r['channel']}", 'Autorização',
                                       r['customer_id'], by_id.get(r['customer_id'], {}).get('name'),
                                       r['channel'], '', r['status'], r['source'], _date(r['updated'])]))
    if _exists(c, 'email_marketing_contacts'):
        for r in c.execute('SELECT email,name,customer_id,status,source,updated FROM email_marketing_contacts '
                           'ORDER BY email'):
            if r['customer_id'] not in masters:
                marketing.append(_row([f"email:{r['email'].lower()}", 'E-mail', r['customer_id'],
                                       r['name'], 'email', r['email'], r['status'], r['source'],
                                       _date(r['updated'])]))
    if _exists(c, 'marketing_suppressions'):
        for r in c.execute('SELECT channel,peer,created FROM marketing_suppressions ORDER BY channel,peer'):
            digest = hashlib.sha256(str(r['peer']).encode()).hexdigest()[:16]
            marketing.append(_row([f"sair:{r['channel']}:{digest}", 'SAIR/bloqueio', '', '', r['channel'],
                                   r['peer'], 'opted_out', '', _date(r['created'])]))
    snapshot['Marketing'] = (['ID', 'Tipo', 'ID cliente', 'Nome', 'Canal', 'Contato', 'Status',
                              'Origem', 'Atualizado em'], marketing)
    return {tab: snapshot[tab] for tab in TABS}


def _secret_setting(c, key):
    value = setting(c, key)
    if not value:
        return ''
    try:
        return decrypt(value)
    except Exception:
        return ''


def config(c):
    return {
        'enabled': setting(c, 'sheets_sync_enabled') == 'true',
        'url_configured': bool(_secret_setting(c, 'sheets_sync_url')),
        'secret_configured': bool(_secret_setting(c, 'sheets_sync_secret')),
    }


def configured(c):
    cfg = config(c)
    return cfg['enabled'] and cfg['url_configured'] and cfg['secret_configured']


def validate_url(value):
    parsed = urlparse(str(value or '').strip())
    if (parsed.scheme != 'https' or parsed.hostname != 'script.google.com'
            or not re.fullmatch(r'/macros/s/[A-Za-z0-9_-]+/exec', parsed.path)):
        raise ValueError('Cole o endereço HTTPS do Apps Script terminado em /exec')
    return str(value).strip()


def save_config(c, body):
    ensure_schema(c)
    if 'url' in body and str(body.get('url') or '').strip():
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',
                  ('sheets_sync_url', encrypt(validate_url(body['url']))))
    if 'secret' in body and str(body.get('secret') or '').strip():
        secret = str(body['secret']).strip()
        if len(secret) < 32 or len(secret) > 200 or any(ch.isspace() for ch in secret):
            raise ValueError('O código secreto deve ter de 32 a 200 caracteres, sem espaços')
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',
                  ('sheets_sync_secret', encrypt(secret)))
    if 'enabled' in body:
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',
                  ('sheets_sync_enabled', 'true' if body['enabled'] in (True, 'true') else 'false'))


def enqueue(c, actor='system', force=False):
    ensure_schema(c)
    if not configured(c):
        return None
    active = c.execute("SELECT id FROM sheets_sync_jobs WHERE status IN ('pending','running') "
                        'ORDER BY id LIMIT 1').fetchone()
    if active:
        return active['id']
    if not force:
        last = setting(c, 'sheets_sync_last_success')
        try:
            if last and time.time() - float(last) < INTERVAL_SECONDS:
                return None
        except ValueError:
            pass
    job_id = c.execute('INSERT INTO sheets_sync_jobs(created,next_attempt) VALUES(?,?)',
                       (time.time(), time.time())).lastrowid
    audit(c, actor, 'sheets_sync_queued', job_id)
    return job_id


def _post(url, payload, poster=None):
    if poster:
        result = poster(url, payload)
    else:
        response = httpx.post(url, json=payload, timeout=45, follow_redirects=True)
        if response.status_code >= 300:
            raise RuntimeError(f'Google respondeu HTTP {response.status_code}')
        result = response.json()
    if not isinstance(result, dict) or result.get('ok') is not True:
        raise RuntimeError(str((result or {}).get('error') or 'Resposta inválida do Apps Script')[:240])
    return result


def send_snapshot(url, secret, snapshot, sync_id, poster=None):
    counts = {}
    for tab in TABS:
        headers, rows = snapshot[tab]
        chunks = [rows[i:i + BATCH_ROWS] for i in range(0, len(rows), BATCH_ROWS)] or [[]]
        for index, chunk in enumerate(chunks):
            _post(url, {
                'action': 'sync', 'secret': secret, 'sync_id': sync_id, 'tab': tab,
                'headers': headers, 'rows': chunk, 'chunk': index,
                'final': index == len(chunks) - 1,
                'all_ids': [r[0] for r in rows] if index == len(chunks) - 1 else [],
            }, poster)
        counts[tab] = len(rows)
    _post(url, {'action': 'finish', 'secret': secret, 'sync_id': sync_id, 'counts': counts}, poster)
    return counts


def process_due(poster=None, now=None):
    now = now or time.time()
    with db() as c:
        ensure_schema(c)
        enqueue(c)
        job = c.execute("SELECT * FROM sheets_sync_jobs WHERE status='pending' AND next_attempt<=? "
                        'ORDER BY id LIMIT 1', (now,)).fetchone()
        if not job or not configured(c):
            return None
        c.execute("UPDATE sheets_sync_jobs SET status='running',started=?,attempts=attempts+1 WHERE id=?",
                  (now, job['id']))
        url = _secret_setting(c, 'sheets_sync_url')
        secret = _secret_setting(c, 'sheets_sync_secret')
        snapshot = build_snapshot(c)
    try:
        counts = send_snapshot(url, secret, snapshot, f"shelby-{job['id']}", poster)
    except Exception as exc:
        error = str(exc)[:300]
        with db() as c:
            attempts = c.execute('SELECT attempts FROM sheets_sync_jobs WHERE id=?', (job['id'],)).fetchone()[0]
            failed = attempts >= MAX_ATTEMPTS
            delay = RETRY_SECONDS[min(attempts - 1, len(RETRY_SECONDS) - 1)]
            c.execute('UPDATE sheets_sync_jobs SET status=?,next_attempt=?,error=?,finished=? WHERE id=?',
                      ('failed' if failed else 'pending', now + delay, error,
                       now if failed else 0, job['id']))
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', ('sheets_sync_last_error', error))
            audit(c, 'system', 'sheets_sync_failed' if failed else 'sheets_sync_retry', job['id'])
        return {'ok': False, 'job_id': job['id'], 'error': error, 'retry': not failed}
    with db() as c:
        c.execute("UPDATE sheets_sync_jobs SET status='done',finished=?,error='',counts=? WHERE id=?",
                  (time.time(), json.dumps(counts, ensure_ascii=False), job['id']))
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',
                  ('sheets_sync_last_success', str(time.time())))
        c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', ('sheets_sync_last_error', ''))
        audit(c, 'system', 'sheets_sync_done', job['id'])
    return {'ok': True, 'job_id': job['id'], 'counts': counts}


def status(c):
    ensure_schema(c)
    cfg = config(c)
    last_job = c.execute('SELECT id,status,attempts,next_attempt,created,finished,error,counts '
                         'FROM sheets_sync_jobs ORDER BY id DESC LIMIT 1').fetchone()
    last_success = setting(c, 'sheets_sync_last_success')
    return {
        **cfg,
        'configured': configured(c),
        'last_success': float(last_success) if last_success else None,
        'last_error': setting(c, 'sheets_sync_last_error'),
        'pending': c.execute("SELECT count(*) FROM sheets_sync_jobs WHERE status IN ('pending','running')").fetchone()[0],
        'last_job': ({**dict(last_job), 'counts': json.loads(last_job['counts'] or '{}')}
                     if last_job else None),
    }


def register(app, require_admin):
    @app.get('/api/sheets-sync/status')
    def sheets_status(s=Depends(require_admin)):
        with db() as c:
            return JSONResponse(status(c), headers={'Cache-Control': 'no-store'})

    @app.put('/api/sheets-sync/config')
    def sheets_config(body: dict, s=Depends(require_admin)):
        with db() as c:
            try:
                save_config(c, body)
            except ValueError as exc:
                raise HTTPException(400, str(exc))
            audit(c, str(s['admin_id']), 'sheets_sync_config', '')
            return status(c)

    @app.post('/api/sheets-sync/generate-secret')
    def sheets_generate(body: dict, s=Depends(require_admin)):
        if body.get('confirmed') is not True:
            raise HTTPException(400, 'Confirme a criação/substituição do código secreto')
        secret = secrets.token_urlsafe(36)
        with db() as c:
            save_config(c, {'secret': secret})
            audit(c, str(s['admin_id']), 'sheets_sync_secret_created', '')
        return JSONResponse({'secret': secret}, headers={'Cache-Control': 'no-store'})

    @app.post('/api/sheets-sync/test')
    def sheets_test(s=Depends(require_admin)):
        with db() as c:
            if not configured(c):
                raise HTTPException(409, 'Salve o endereço, o código secreto e ligue a sincronização')
            url = _secret_setting(c, 'sheets_sync_url')
            secret = _secret_setting(c, 'sheets_sync_secret')
        try:
            _post(url, {'action': 'ping', 'secret': secret})
        except Exception as exc:
            raise HTTPException(502, f'Não consegui falar com a planilha: {str(exc)[:180]}')
        with db() as c:
            audit(c, str(s['admin_id']), 'sheets_sync_test', 'ok')
        return {'ok': True}

    @app.post('/api/sheets-sync/sync-now')
    def sheets_sync_now(s=Depends(require_admin)):
        with db() as c:
            if not configured(c):
                raise HTTPException(409, 'A sincronização ainda não está configurada')
            job_id = enqueue(c, str(s['admin_id']), force=True)
            return {'ok': True, 'job_id': job_id, 'status': status(c)}
