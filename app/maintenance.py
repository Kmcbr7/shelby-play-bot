"""Rotinas essenciais: lembrete de renovação e backup diário do banco."""
import gzip
import os
import shutil
import sqlite3
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from .config import DATA, DB_PATH
from .db import db, setting, queue, audit
from .security import decrypt

TZ = ZoneInfo('America/Sao_Paulo')
KEEP_BACKUPS = 7
BACKUP_DIR = DATA / 'backups'
STAGES = (('d3', 3 * 86400, 'vence em 3 dias'), ('d1', 86400, 'vence amanhã'), ('d0', 0, 'venceu'))


def parse_expiry(value):
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        for fmt in ('%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d/%m/%Y'):
            try:
                d = datetime.strptime(value, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    return (d if d.tzinfo else d.replace(tzinfo=TZ)).timestamp()


def stage_for(delta):
    """delta = segundos até o vencimento. Só um estágio por janela; nada após 2 dias vencido."""
    if delta <= -2 * 86400:
        return None
    if delta <= 0:
        return 'd0'
    if delta <= 86400:
        return 'd1'
    if delta <= 3 * 86400:
        return 'd3'
    return None


def renewal_text(name, stage, expires_label):
    first = (name or '').split()[0] if name else ''
    hello = f'Olá, {first}! ' if first else 'Olá! '
    if stage == 'd3':
        return f'⏰ {hello}Seu plano Shelby Systems vence em 3 dias ({expires_label}).\n\nRenove agora pelo Pix e continue assistindo sem interrupção.'
    if stage == 'd1':
        return f'⏰ {hello}Seu plano Shelby Systems vence amanhã ({expires_label}).\n\nRenove agora e evite ficar sem acesso.'
    return f'🔒 {hello}Seu plano Shelby Systems venceu ({expires_label}).\n\nRenove em poucos segundos pelo Pix e volte a assistir hoje mesmo.'


def send_ticket_sla_alerts(now=None, limit=25):
    """Avisa a equipe sobre chamados sem primeira resposta; nunca envia ao cliente."""
    now = now or time.time()
    sent = 0
    from .notifications import notify
    with db() as c:
        rows = c.execute(
            """SELECT t.id, t.category, t.created, COALESCE(cu.name, 'Cliente') AS name
               FROM tickets t LEFT JOIN customers cu ON cu.id=t.customer_id
               WHERE t.status='open' AND t.created<?
                 AND NOT EXISTS (
                   SELECT 1 FROM support_messages m
                   WHERE m.ticket_id=t.id AND m.direction IN ('outgoing','ai')
                 )
               ORDER BY t.created LIMIT ?""",
            (now - 15 * 60, limit),
        ).fetchall()
        for row in rows:
            window = int(row['created'] // (15 * 60))
            key = f"ticket-sla:{row['id']}:{window}"
            if c.execute('SELECT 1 FROM settings WHERE key=?', (key,)).fetchone():
                continue
            notify(c, f"SLA de atendimento · chamado #{row['id']}",
                   f"{row['name']} · {row['category']} está aberto há mais de 15 minutos sem primeira resposta.")
            c.execute('INSERT INTO settings(key,value) VALUES(?,"sent")', (key,))
            audit(c, 'system', 'ticket_sla_alert', row['id'])
            sent += 1
    return sent

def send_renewal_reminders(now=None, limit=25):
    now = now or time.time()
    local = datetime.fromtimestamp(now, TZ)
    sent = 0
    with db() as c:
        if setting(c, 'renewal_reminders_enabled') != 'true':
            return 0
        # Mensagem de serviço, mas só em horário comercial.
        if not 9 <= local.hour < 20:
            return 0
        rows = c.execute('SELECT id,name,expires FROM customers WHERE ever_client=1 AND COALESCE(archived,0)=0 AND expires!=""').fetchall()
        for row in rows:
            if sent >= limit:
                break
            ts = parse_expiry(row['expires'])
            if ts is None:
                continue
            stage = stage_for(ts - now)
            if not stage:
                continue
            key = f'renewal:{row["id"]}:{row["expires"]}:{stage}'
            if c.execute('SELECT 1 FROM settings WHERE key=?', (key,)).fetchone():
                continue
            # Pedido de renovação em andamento: não incomoda.
            if c.execute('SELECT 1 FROM orders WHERE customer_id=? AND status IN ("awaiting_payment","review","paid") AND created>?', (row['id'], now - 3 * 86400)).fetchone():
                continue
            identities = c.execute('SELECT i.channel,i.peer,COALESCE(cv.paused,0) paused,COALESCE(cv.last_seen,0) seen FROM identities i LEFT JOIN conversations cv ON cv.channel=i.channel AND cv.peer=i.peer WHERE i.customer_id=? ORDER BY seen DESC', (row['id'],)).fetchall()
            target = next((i for i in identities if not i['paused']), None)
            if not target:
                continue
            label = datetime.fromtimestamp(ts, TZ).strftime('%d/%m/%Y')
            queue(c, target['channel'], target['peer'], renewal_text(row['name'], stage, label), [['renew_current', '🔄 Renovar agora'], ['support', '🛠️ Falar com suporte']])
            c.execute('INSERT INTO settings VALUES(?,"sent")', (key,))
            audit(c, 'system', 'renewal_reminder_' + stage, row['id'])
            sent += 1
    return sent


# ---------------------------------------------------------------- backup

def telegram_token(c):
    env = os.getenv('TELEGRAM_BOT_TOKEN', '')
    if env and env != 'CHANGE_ME':
        return env
    for value in [setting(c, 'telegram_token')] + [r[0] for r in c.execute('SELECT token FROM service_accounts WHERE channel="telegram" AND token!="" AND enabled=1 ORDER BY attendance DESC,id')]:
        if not value:
            continue
        try:
            return decrypt(value)
        except Exception:
            if ':' in value:
                return value
    return ''


def list_backups():
    if not BACKUP_DIR.exists():
        return []
    return sorted(BACKUP_DIR.glob('shelby-*.db.gz'), reverse=True)


def make_backup():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(TZ).strftime('%Y%m%d-%H%M%S')
    raw = BACKUP_DIR / f'shelby-{stamp}.db'
    with sqlite3.connect(DB_PATH) as source, sqlite3.connect(raw) as target:
        source.backup(target)
    final = BACKUP_DIR / f'shelby-{stamp}.db.gz'
    with open(raw, 'rb') as src, gzip.open(final, 'wb', compresslevel=6) as dst:
        shutil.copyfileobj(src, dst)
    raw.unlink()
    os.chmod(final, 0o600)
    for old in list_backups()[KEEP_BACKUPS:]:
        old.unlink(missing_ok=True)
    return final


def send_backup_telegram(path):
    with db() as c:
        enabled = setting(c, 'backup_telegram_enabled') == 'true'
        peer = setting(c, 'admin_telegram_peer')
        token = telegram_token(c) if enabled else ''
    if not (enabled and peer and token):
        return 'skipped'
    if path.stat().st_size > 45 * 1024 * 1024:
        return 'too_large'
    caption = f'🗄️ Backup Shelby Systems · {datetime.now(TZ).strftime("%d/%m/%Y %H:%M")}\nGuarde também o .env (ENCRYPTION_KEY). Sem ele os segredos não podem ser lidos.'
    with open(path, 'rb') as fh:
        r = httpx.post(f'https://api.telegram.org/bot{token}/sendDocument', data={'chat_id': peer, 'caption': caption}, files={'document': (path.name, fh, 'application/gzip')}, timeout=60)
    return 'sent' if r.status_code < 300 and r.json().get('ok') else f'http_{r.status_code}'


def run_backup(actor='system'):
    path = make_backup()
    try:
        delivery = send_backup_telegram(path)
    except Exception:
        delivery = 'error'
    with db() as c:
        c.execute('INSERT OR REPLACE INTO settings VALUES("backup_last",?)', (f'{time.time()}|{path.name}|{delivery}',))
        audit(c, actor, 'backup_created', f'{path.name}:{delivery}')
    return path, delivery


def daily_backup_due(now=None):
    now = now or time.time()
    local = datetime.fromtimestamp(now, TZ)
    if local.hour < 3:
        return False
    with db() as c:
        last = setting(c, 'backup_last')
    if not last:
        return True
    try:
        last_ts = float(last.split('|', 1)[0])
    except ValueError:
        return True
    return datetime.fromtimestamp(last_ts, TZ).date() < local.date()


def tick():
    """Executado em thread pelo housekeeping a cada ciclo."""
    result = {}
    try:
        result['ticket_sla_alerts'] = send_ticket_sla_alerts()
    except Exception as exc:
        result['ticket_sla_error'] = str(exc)[:120]
    try:
        result['reminders'] = send_renewal_reminders()
    except Exception as exc:
        result['reminders_error'] = str(exc)[:120]
    try:
        if daily_backup_due():
            result['backup'] = run_backup()[1]
    except Exception as exc:
        result['backup_error'] = str(exc)[:120]
    return result


def register(app, require_admin):
    @app.get('/api/maintenance/status')
    def maintenance_status(s=Depends(require_admin)):
        with db() as c:
            last = setting(c, 'backup_last')
            preview = []
            now = time.time()
            for row in c.execute('SELECT id,name,expires FROM customers WHERE ever_client=1 AND COALESCE(archived,0)=0 AND expires!=""'):
                ts = parse_expiry(row['expires'])
                if ts is not None and stage_for(ts - now):
                    preview.append({'id': row['id'], 'name': row['name'], 'expires': row['expires'], 'stage': stage_for(ts - now)})
            info = {'renewal_reminders_enabled': setting(c, 'renewal_reminders_enabled') == 'true',
                    'backup_telegram_enabled': setting(c, 'backup_telegram_enabled') == 'true',
                    'telegram_ready': bool(setting(c, 'admin_telegram_peer') and telegram_token(c)),
                    'reminder_window': preview[:50], 'reminder_count': len(preview)}
        parts = last.split('|') if last else []
        info['backup_last'] = {'at': float(parts[0]), 'file': parts[1], 'delivery': parts[2]} if len(parts) == 3 else None
        info['backups'] = [{'file': p.name, 'size': p.stat().st_size} for p in list_backups()]
        return JSONResponse(info, headers={'Cache-Control': 'no-store'})

    @app.put('/api/maintenance/config')
    def maintenance_config(body: dict, s=Depends(require_admin)):
        with db() as c:
            for key in ('renewal_reminders_enabled', 'backup_telegram_enabled'):
                if key in body:
                    value = 'true' if body[key] in (True, 'true') else 'false'
                    c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, value))
            audit(c, str(s['admin_id']), 'maintenance_config', '')
        return {'ok': True}

    @app.post('/api/maintenance/backup')
    def maintenance_backup(s=Depends(require_admin)):
        path, delivery = run_backup(str(s['admin_id']))
        return {'ok': True, 'file': path.name, 'delivery': delivery}

    @app.get('/api/maintenance/backup/{name}')
    def maintenance_download(name: str, s=Depends(require_admin)):
        match = next((p for p in list_backups() if p.name == name), None)
        if not match:
            raise HTTPException(404, 'Backup não encontrado')
        with db() as c:
            audit(c, str(s['admin_id']), 'backup_downloaded', name)
        return FileResponse(match, filename=name, media_type='application/gzip', headers={'Cache-Control': 'no-store'})
