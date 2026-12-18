"""E-mail marketing Shelby via Brevo gratuito, anti-spam por desenho.

Regras travadas no servidor (a tela não consegue afrouxar):
- Só recebe quem deu consentimento explícito (opted_in). E-mail capturado
  sem consentimento fica 'pending' e nunca entra em campanha.
- Toda mensagem leva rodapé com link SAIR (token único por contato) e
  identificação da Shelby; descadastro é imediato e definitivo até novo opt-in.
- Brevo gratuito = 300 e-mails/dia. Teto de marketing: 250/dia, reservando
  50 para recibo/recuperação de senha (transacional nunca fica sem cota).
- Mesmo contato: no máximo 1 campanha a cada 3 dias.
- Ritmo: lote com intervalo mínimo entre envios (piso 2s) e pausa a cada
  50 envios, para não parecer disparo robótico.
- Backup automático diário da lista em CSV + XLSX (abre no Google Sheets),
  com rotação de 30 dias, em <data>/backups/. Integração direta com Sheets
  exige OAuth/conta de serviço do Google (credencial do dono) — fica para
  depois; até lá, importar o CSV/XLSX no Sheets é 1 clique.
"""
import csv
import hashlib
import html
import io
import os
import re
import secrets
import time
import zipfile
from datetime import datetime, timezone
from xml.sax.saxutils import escape as xml_escape

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]{2,}$')
DAILY_CAP = 250            # Brevo free 300/dia; 50 reservados ao transacional
COOLDOWN_DAYS = 3          # mesmo contato, 1 campanha a cada 3 dias
MIN_INTERVAL_SECONDS = 2   # piso entre envios
PAUSE_EVERY = 50           # pausa humana a cada 50 envios
PAUSE_SECONDS = 120
BACKUP_KEEP_DAYS = 30

SCHEMA = '''
CREATE TABLE IF NOT EXISTS email_marketing_contacts(
  email TEXT PRIMARY KEY, name TEXT DEFAULT '', customer_id INTEGER,
  status TEXT DEFAULT 'pending', source TEXT DEFAULT '', token TEXT UNIQUE,
  created REAL, updated REAL, last_sent REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS email_marketing_campaigns(
  id INTEGER PRIMARY KEY, title TEXT, subject TEXT, body TEXT,
  status TEXT DEFAULT 'draft', created REAL, sent INTEGER DEFAULT 0,
  skipped INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS email_marketing_sends(
  id INTEGER PRIMARY KEY, campaign_id INTEGER, email TEXT, status TEXT,
  detail TEXT DEFAULT '', created REAL);
CREATE INDEX IF NOT EXISTS email_mkt_sends_day
  ON email_marketing_sends(status, created);
'''


def ensure_schema(c):
    c.executescript(SCHEMA)


def valid_email(value):
    return bool(value and len(value) <= 254 and EMAIL_RE.match(value.strip().lower()))


def capture_email(c, email, name='', source='painel', consent=False, customer_id=None, now=None):
    """Captura de e-mail (fluxo do bot, painel ou pós-compra).

    Sem consentimento explícito fica 'pending' (guardado para backup/contato
    transacional, fora de campanha). Quem já saiu (opted_out) só volta com
    novo consentimento explícito.
    """
    ensure_schema(c)
    email = (email or '').strip().lower()
    if not valid_email(email):
        raise ValueError('E-mail inválido')
    now = now or time.time()
    row = c.execute('SELECT * FROM email_marketing_contacts WHERE email=?', (email,)).fetchone()
    if row is None:
        status = 'opted_in' if consent else 'pending'
        c.execute('INSERT INTO email_marketing_contacts VALUES(?,?,?,?,?,?,?,?,0)',
                  (email, (name or '').strip(), customer_id, status, source,
                   secrets.token_urlsafe(24), now, now))
        return {'email': email, 'status': status, 'created': True}
    status = row['status']
    if consent and status != 'opted_in':
        status = 'opted_in'
    c.execute('UPDATE email_marketing_contacts SET name=COALESCE(NULLIF(?,?),name),'
              'customer_id=COALESCE(?,customer_id),status=?,source=?,updated=? WHERE email=?',
              ((name or '').strip(), '', customer_id, status, source, now, email))
    return {'email': email, 'status': status, 'created': False}


def sync_from_customers(c, now=None):
    """Traz e-mails já cadastrados em customers como 'pending' (sem consentimento
    de marketing presumido — cliente de recibo não é assinante de promoção)."""
    ensure_schema(c)
    now = now or time.time()
    added = 0
    try:
        rows = c.execute("SELECT id,name,email FROM customers WHERE email<>''").fetchall()
    except Exception:
        return 0
    for r in rows:
        if valid_email(r['email'] or ''):
            before = c.execute('SELECT 1 FROM email_marketing_contacts WHERE email=?',
                               (r['email'].strip().lower(),)).fetchone()
            capture_email(c, r['email'], r['name'] or '', 'cadastro de cliente',
                          consent=False, customer_id=r['id'], now=now)
            added += 0 if before else 1
    return added


def unsubscribe(c, token, now=None):
    ensure_schema(c)
    row = c.execute('SELECT email FROM email_marketing_contacts WHERE token=?', (token,)).fetchone()
    if not row:
        return None
    c.execute("UPDATE email_marketing_contacts SET status='opted_out',updated=? WHERE email=?",
              (now or time.time(), row['email']))
    return row['email']


def sent_today(c, now=None):
    ensure_schema(c)
    now = now or time.time()
    start = datetime.fromtimestamp(now, timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0).timestamp()
    return c.execute("SELECT count(*) FROM email_marketing_sends WHERE status='sent' AND created>=?",
                     (start,)).fetchone()[0]


def eligible(c, now=None, daily_cap=DAILY_CAP, cooldown_days=COOLDOWN_DAYS):
    """Quem pode receber agora: opted_in, fora do cooldown, dentro do teto do dia."""
    ensure_schema(c)
    now = now or time.time()
    remaining = max(0, min(daily_cap, DAILY_CAP) - sent_today(c, now))
    rows = c.execute(
        "SELECT * FROM email_marketing_contacts WHERE status='opted_in' "
        'AND last_sent<=? ORDER BY last_sent, created',
        (now - cooldown_days * 86400,)).fetchall()
    return {'remaining_today': remaining, 'eligible': [dict(r) for r in rows[:remaining]],
            'waiting_cooldown': c.execute(
                "SELECT count(*) FROM email_marketing_contacts WHERE status='opted_in' AND last_sent>?",
                (now - cooldown_days * 86400,)).fetchone()[0]}


def _marketing_key_status(c):
    try:
        from .email_campaign_ai import marketing_key_status
        return marketing_key_status(c)
    except Exception:
        return {'configured':False,'using_fallback':True,'warning':'Cole a chave Gemini separada do Marketing.'}

def summary(c, now=None):
    ensure_schema(c)
    counts = {r['status']: r['n'] for r in c.execute(
        'SELECT status,count(*) n FROM email_marketing_contacts GROUP BY status')}
    e = eligible(c, now)
    return {'opted_in': counts.get('opted_in', 0), 'pending': counts.get('pending', 0),
            'opted_out': counts.get('opted_out', 0), 'sent_today': sent_today(c, now),
            'daily_cap': DAILY_CAP, 'remaining_today': e['remaining_today'],
            'eligible_now': len(e['eligible']), 'waiting_cooldown': e['waiting_cooldown'],
            'marketing_ai_key': _marketing_key_status(c)}


def _footer(base_url, token):
    link = f"{(base_url or '').rstrip('/')}/email/sair/{token}"
    text = (f"\n\n—\nShelby Systems · Você recebe porque autorizou novidades por e-mail.\n"
            f"Não quer mais? Toque para sair: {link}")
    html_part = (f'<hr><p style="color:#888;font-size:12px">Shelby Systems · Você recebe porque '
                 f'autorizou novidades por e-mail. <a href="{html.escape(link)}">Sair da lista</a></p>')
    return text, html_part


def send_campaign(c, title, subject, body, sender, base_url='', now=None,
                  interval_seconds=MIN_INTERVAL_SECONDS, sleep=time.sleep, dry_run=False,
                  headline='', cta_text='', cta_url='', banner=True,
                  banner_subheadline='', banner_badge='', banner_image_url='',
                  banner_style='shelby', approved=False):
    """sender(email, subject, text, html) -> None (em produção: Brevo via
    email_smtp.send_email). dry_run só simula e devolve quem receberia."""
    ensure_schema(c)
    now = now or time.time()
    if len((subject or '').strip()) < 3 or len((body or '').strip()) < 10:
        raise ValueError('Preencha assunto e mensagem')
    if cta_url and not re.match(r'https?://', cta_url.strip()):
        raise ValueError('O link do banner/botão precisa começar com https://')
    if banner_image_url and not (re.match(r'https?://', banner_image_url.strip())
                                  or banner_image_url.strip().startswith('/email/banner/')):
        raise ValueError('Imagem modelo inválida: envie a imagem pelo botão do painel.')
    # Nada dispara sem o dono ver a prévia (banner incluso) e aprovar.
    if not dry_run and not approved:
        raise ValueError('Confira a prévia do e-mail e aprove a campanha antes de enviar.')
    plan = eligible(c, now)
    targets = plan['eligible']
    if dry_run:
        return {'dry_run': True, 'would_send': len(targets),
                'remaining_today': plan['remaining_today'],
                'waiting_cooldown': plan['waiting_cooldown']}
    cur = c.execute('INSERT INTO email_marketing_campaigns(title,subject,body,status,created) '
                    "VALUES(?,?,?,'sending',?)", (title, subject.strip(), body.strip(), now))
    campaign_id = cur.lastrowid
    interval = max(MIN_INTERVAL_SECONDS, interval_seconds or 0)
    sent = failed = 0
    for i, contact in enumerate(targets):
        first = (contact['name'] or '').split(' ')[0]
        text = body.replace('{primeiro_nome}', first or 'tudo bem')
        foot_text, foot_html = _footer(base_url, contact['token'])
        from .email_banner import render_email_html
        html_body = render_email_html(
            text, headline=(headline or subject).strip(), cta_text=cta_text.strip(),
            cta_url=cta_url.strip(), base_url=base_url, footer_html=foot_html,
            banner=banner, banner_subheadline=banner_subheadline.strip(),
            banner_badge=banner_badge.strip(),
            banner_image_url=banner_image_url.strip(), banner_style=banner_style)
        try:
            sender(contact['email'], subject.strip(), text + foot_text, html_body)
            status, detail = 'sent', ''
            sent += 1
            c.execute('UPDATE email_marketing_contacts SET last_sent=? WHERE email=?',
                      (now, contact['email']))
        except Exception as exc:  # falha de 1 não derruba a campanha
            status, detail = 'failed', str(exc)[:200]
            failed += 1
        c.execute('INSERT INTO email_marketing_sends(campaign_id,email,status,detail,created) '
                  'VALUES(?,?,?,?,?)', (campaign_id, contact['email'], status, detail, now))
        if i + 1 < len(targets):
            sleep(PAUSE_SECONDS if (i + 1) % PAUSE_EVERY == 0 else interval)
    c.execute("UPDATE email_marketing_campaigns SET status='done',sent=?,skipped=? WHERE id=?",
              (sent, failed, campaign_id))
    return {'campaign_id': campaign_id, 'sent': sent, 'failed': failed,
            'remaining_today': max(0, plan['remaining_today'] - sent)}


# ---------- Backup / exportação (CSV + XLSX p/ Google Sheets) ----------
EXPORT_COLUMNS = ['email', 'nome', 'status', 'origem', 'cadastrado_em', 'ultimo_envio']


def _export_rows(c):
    ensure_schema(c)
    rows = []
    for r in c.execute('SELECT * FROM email_marketing_contacts ORDER BY created'):
        fmt = lambda ts: datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%d %H:%M') if ts else ''
        rows.append([r['email'], r['name'] or '', r['status'], r['source'] or '',
                     fmt(r['created']), fmt(r['last_sent'])])
    return rows


def export_csv(c):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(EXPORT_COLUMNS)
    writer.writerows(_export_rows(c))
    return ('\ufeff' + buf.getvalue()).encode('utf-8')  # BOM: Sheets/Excel abrem certo


def export_xlsx(c):
    """XLSX mínimo sem dependência (OpenXML), abre no Google Sheets/Excel."""
    rows = [EXPORT_COLUMNS] + _export_rows(c)
    sheet_rows = []
    for ri, row in enumerate(rows, 1):
        cells = ''.join(
            f'<c r="{chr(65+ci)}{ri}" t="inlineStr"><is><t>{xml_escape(str(v))}</t></is></c>'
            for ci, v in enumerate(row))
        sheet_rows.append(f'<row r="{ri}">{cells}</row>')
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>')
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Contatos de e-mail" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
             '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', types)
        z.writestr('_rels/.rels', rels)
        z.writestr('xl/workbook.xml', workbook)
        z.writestr('xl/_rels/workbook.xml.rels', wb_rels)
        z.writestr('xl/worksheets/sheet1.xml', sheet)
    return buf.getvalue()


def backup_now(c, data_dir, now=None):
    """Backup automático: grava CSV+XLSX do dia e apaga os com +30 dias.
    Chamar 1x/dia pelo worker/manutenção; idempotente no mesmo dia."""
    now = now or time.time()
    folder = os.path.join(data_dir, 'backups')
    os.makedirs(folder, exist_ok=True)
    stamp = datetime.fromtimestamp(now, timezone.utc).strftime('%Y-%m-%d')
    paths = []
    for ext, blob in (('csv', export_csv(c)), ('xlsx', export_xlsx(c))):
        path = os.path.join(folder, f'email-contatos-{stamp}.{ext}')
        with open(path, 'wb') as fh:
            fh.write(blob)
        paths.append(path)
    cutoff = now - BACKUP_KEEP_DAYS * 86400
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if name.startswith('email-contatos-') and os.path.getmtime(path) < cutoff:
            os.remove(path)
    return paths


def register(app, require_admin, db_factory, sender_factory, base_url='', data_dir='data', ai_caller_factory=None):
    """Rotas do painel + página pública de SAIR. Imports pesados ficam aqui
    para o núcleo ser testável sem FastAPI."""
    from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
    from fastapi.responses import FileResponse, HTMLResponse, Response
    from pydantic import BaseModel, Field

    class Capture(BaseModel):
        email: str = Field(max_length=254)
        name: str = Field(default='', max_length=120)
        consent: bool = False
        source: str = Field(default='painel', max_length=120)

    class AiBrief(BaseModel):
        objective: str = Field(min_length=5, max_length=600)
        offer: str = Field(min_length=3, max_length=600)
        audience: str = Field(default='', max_length=200)
        tone: str = Field(default='premium', max_length=20)
        price: str = Field(default='', max_length=120)
        deadline: str = Field(default='', max_length=120)
        cta_url: str = Field(default='', max_length=300)
        banner_style: str = Field(default='shelby', max_length=20)
        banner_instruction: str = Field(default='', max_length=300)
        banner_mode: str = Field(default='ia', max_length=20)
        banner_image_url: str = Field(default='', max_length=300)

    class MarketingKey(BaseModel):
        key: str = Field(min_length=20, max_length=300)

    class Campaign(BaseModel):
        title: str = Field(min_length=3, max_length=100)
        subject: str = Field(min_length=3, max_length=150)
        body: str = Field(min_length=10, max_length=5000)
        dry_run: bool = True
        headline: str = Field(default='', max_length=150)
        cta_text: str = Field(default='', max_length=60)
        cta_url: str = Field(default='', max_length=300)
        banner: bool = True
        banner_subheadline: str = Field(default='', max_length=150)
        banner_badge: str = Field(default='', max_length=30)
        banner_image_url: str = Field(default='', max_length=300)
        banner_style: str = Field(default='shelby', max_length=20)
        approved: bool = False

    router = APIRouter(prefix='/api/ui/marketing/email', dependencies=[Depends(require_admin)])

    @router.get('')
    def listing():
        with db_factory() as c:
            sync_from_customers(c)
            return summary(c)

    @router.post('/contacts')
    def capture(body: Capture):
        with db_factory() as c:
            try:
                return capture_email(c, body.email, body.name, body.source, body.consent)
            except ValueError as exc:
                raise HTTPException(422, str(exc))

    @router.post('/campaigns')
    def campaign(body: Campaign):
        with db_factory() as c:
            try:
                return send_campaign(c, body.title, body.subject, body.body,
                                     sender_factory(c), base_url=base_url, dry_run=body.dry_run,
                                     headline=body.headline, cta_text=body.cta_text,
                                     cta_url=body.cta_url, banner=body.banner,
                                     banner_subheadline=body.banner_subheadline,
                                     banner_badge=body.banner_badge,
                                     banner_image_url=body.banner_image_url,
                                     banner_style=body.banner_style,
                                     approved=body.approved)
            except ValueError as exc:
                raise HTTPException(422, str(exc))

    @router.put('/ai/key')
    def ai_key(body: MarketingKey):
        from . import email_campaign_ai
        with db_factory() as c:
            try:
                status=email_campaign_ai.save_marketing_key(c, body.key)
                return {'ok':True,'marketing_ai_key':status,'message':'✅ Chave Gemini do Marketing salva criptografada. Agora toque em Testar chave do Marketing.'}
            except ValueError as exc:
                raise HTTPException(422, str(exc))

    @router.post('/ai/key/test')
    def ai_key_test():
        from . import email_campaign_ai
        with db_factory() as c:
            return email_campaign_ai.test_marketing_key(c, ai_caller_factory)

    @router.post('/ai/generate')
    def ai_generate(body: AiBrief):
        # Gera variações editáveis; nunca envia. Preço/desconto/prazo/link
        # inventados pela IA são recusados em email_campaign_ai.
        from . import email_campaign_ai
        with db_factory() as c:
            try:
                caller = ai_caller_factory(c) if ai_caller_factory else email_campaign_ai.gemini_caller(c)
                result = email_campaign_ai.generate(body.model_dump(), caller)
                result['provider_label'] = getattr(caller, 'provider_label', 'IA configurada')
                result['model'] = getattr(caller, 'model', '')
                result['warning'] = getattr(caller, 'warning', '')
                result['using_fallback'] = getattr(caller, 'using_fallback', False)
                return result
            except ValueError as exc:
                raise HTTPException(422, str(exc))
            except Exception:
                raise HTTPException(502, 'Não consegui falar com a IA agora. Confira a chave Gemini do Marketing nesta tela e tente de novo.')

    @router.post('/banner-model')
    async def banner_model(file: UploadFile = File(...)):
        """Imagem modelo do dono para o banner (usar ou adaptar com IA).

        Valida tipo pelo conteúdo e tamanho, guarda com nome impossível de
        adivinhar em <data>/email-banners/ e devolve o caminho público que
        vai no e-mail. Só admin envia; a imagem em si é pública pelo link
        (precisa abrir na caixa de entrada do cliente)."""
        raw = await file.read(5 * 1024 * 1024 + 1)
        if len(raw) > 5 * 1024 * 1024:
            raise HTTPException(413, 'Imagem muito grande: máximo de 5 MB.')
        ext = ('png' if raw.startswith(b'\x89PNG\r\n\x1a\n')
               else 'jpg' if raw.startswith(b'\xff\xd8\xff')
               else 'webp' if raw.startswith(b'RIFF') and raw[8:12] == b'WEBP'
               else None)
        if not ext:
            raise HTTPException(422, 'Envie uma imagem PNG, JPG ou WebP.')
        folder = os.path.join(data_dir, 'email-banners')
        os.makedirs(folder, exist_ok=True)
        name = secrets.token_hex(16) + '.' + ext
        with open(os.path.join(folder, name), 'wb') as fh:
            fh.write(raw)
        return {'banner_image_url': '/email/banner/' + name}

    @router.get('/export.csv')
    def download_csv():
        with db_factory() as c:
            return Response(export_csv(c), media_type='text/csv',
                            headers={'Content-Disposition': 'attachment; filename="email-contatos.csv"'})

    @router.get('/export.xlsx')
    def download_xlsx():
        with db_factory() as c:
            return Response(export_xlsx(c),
                            media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                            headers={'Content-Disposition': 'attachment; filename="email-contatos.xlsx"'})

    @router.post('/backup')
    def backup():
        with db_factory() as c:
            return {'files': [os.path.basename(p) for p in backup_now(c, data_dir)]}

    app.include_router(router)

    @app.get('/email/banner/{name}')
    def banner_file(name: str):
        if not re.fullmatch(r'[0-9a-f]{32}\.(png|jpg|webp)', name or ''):
            raise HTTPException(404)
        path = os.path.join(data_dir, 'email-banners', name)
        if not os.path.isfile(path):
            raise HTTPException(404)
        media = {'png': 'image/png', 'jpg': 'image/jpeg', 'webp': 'image/webp'}[name.rsplit('.', 1)[1]]
        return FileResponse(path, media_type=media,
                            headers={'Cache-Control': 'public, max-age=86400'})

    @app.get('/email/sair/{token}', response_class=HTMLResponse)
    def sair(token: str):
        with db_factory() as c:
            email = unsubscribe(c, token)
        msg = ('Pronto, você saiu da lista de novidades da Shelby Systems. '
               'Recibos e avisos da sua conta continuam normalmente.') if email else \
              'Link inválido ou já utilizado.'
        return f'<meta charset="utf-8"><body style="font-family:sans-serif;padding:40px;text-align:center"><h2>Shelby Systems</h2><p>{msg}</p></body>'
