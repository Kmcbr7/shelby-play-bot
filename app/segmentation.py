"""Segmentação automática: estágio derivado + interesse persistido + consentimento.

Interesse é histórico (persistido). Estágio e consentimento são derivados na
leitura, para nunca ficarem desatualizados pelo relógio.
"""
import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo('America/Sao_Paulo')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS customer_interests(
 customer_id INTEGER REFERENCES customers(id) ON DELETE CASCADE,
 interest TEXT NOT NULL, first_seen REAL, last_seen REAL,
 PRIMARY KEY(customer_id, interest));
CREATE INDEX IF NOT EXISTS customer_interests_interest ON customer_interests(interest);
'''

# Rótulos amigáveis exibidos no painel (chave interna -> texto em português).
TAG_LABELS = {
    'novo': 'Novo', 'fez-teste': 'Fez teste', 'abandonou-pix': 'Abandonou Pix',
    'aguardando-pix': 'Aguardando Pix', 'aguardando-conferencia': 'Aguardando conferência',
    'comprou': 'Comprou', 'ativo': 'Ativo',
    'vencendo': 'Vencendo em 7 dias', 'vencido': 'Vencido',
    'validade-desconhecida': 'Validade desconhecida', 'suporte-aberto': 'Suporte aberto',
    'interesse:tv': 'Interesse: TV e planos',
    'interesse:produto:apps-tv': 'Interesse: Aplicativos de TV',
    'interesse:produto:apps-modificados': 'Interesse: Bases de Apps',\n    'interesse:produto:bases-apps': 'Interesse: Bases de Apps',
    'interesse:produto:fluxos-prontos': 'Interesse: Fluxos prontos',
    'interesse:produto:cursos-ebooks': 'Interesse: Cursos e eBooks',
    'interesse:produto:prompts-ia': 'Interesse: Prompts para IA',
    'interesse:produto:scripts': 'Interesse: Scripts',
    'interesse:servico:programacao': 'Interesse: Programação',
    'interesse:servico:desenvolvimento': 'Interesse: Desenvolvimento',
    'interesse:servico:web-design': 'Interesse: Web Design',
    'interesse:servico:automacoes': 'Interesse: Bots e automações',
    'interesse:servico:robos-grupos': 'Interesse: Bot Gestor',
    'interesse:servico:manutencao-pc': 'Interesse: Assistência Técnica',
    'interesse:servico:outro': 'Interesse: Outro serviço',
    'aceita-ofertas:whatsapp': 'Aceita ofertas · WhatsApp',
    'aceita-ofertas:telegram': 'Aceita ofertas · Telegram',
    'nao-quer-ofertas:whatsapp': 'Não quer ofertas · WhatsApp',
    'nao-quer-ofertas:telegram': 'Não quer ofertas · Telegram',
}


def upgrade(c):
    cols = {r['name'] for r in c.execute('PRAGMA table_info(customers)')}
    if 'first_seen' not in cols:
        c.execute('ALTER TABLE customers ADD COLUMN first_seen REAL DEFAULT 0')
    cols = {r['name'] for r in c.execute('PRAGMA table_info(marketing_campaigns)')}
    if cols and 'audience_filters' not in cols:
        c.execute("ALTER TABLE marketing_campaigns ADD COLUMN audience_filters TEXT DEFAULT '{}'")


def record_interest(c, customer_id, interest):
    if not customer_id or not interest:
        return
    now = time.time()
    c.execute(
        'INSERT INTO customer_interests VALUES(?,?,?,?) '
        'ON CONFLICT(customer_id,interest) DO UPDATE SET last_seen=excluded.last_seen',
        (customer_id, interest, now, now))
    c.execute('UPDATE customers SET first_seen=? WHERE id=? AND coalesce(first_seen,0)=0',
              (now, customer_id))


def _expiry_ts(value):
    if not value:
        return None
    try:
        date = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        for fmt in ('%d/%m/%Y %H:%M:%S', '%d/%m/%Y'):
            try:
                date = datetime.strptime(str(value), fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=TZ)
    return date.timestamp()


def tags_for(c, customer, now=None):
    """Etiquetas atuais de um cliente (dict ou Row com id/ever_client/expires)."""
    now = time.time() if now is None else now
    cid = customer['id']
    tags = []
    orders = c.execute(
        'SELECT status,created FROM orders WHERE customer_id=? ORDER BY id DESC', (cid,)).fetchall()
    bought = any(o['status'] in ('paid', 'fulfilled') for o in orders)
    trial = c.execute('SELECT status FROM trials WHERE customer_id=?', (cid,)).fetchone()
    if customer['ever_client']:
        ts = _expiry_ts(customer['expires'])
        if ts is None:
            tags.append('validade-desconhecida')
        elif ts <= now:
            tags.append('vencido')
        elif ts <= now + 7 * 86400:
            tags.extend(['ativo', 'vencendo'])
        else:
            tags.append('ativo')
    if bought:
        tags.append('comprou')
    if trial and trial['status'] in ('generated', 'expired'):
        tags.append('fez-teste')
    # A situação de pagamento pertence a cada pedido, não ao histórico inteiro
    # do cliente. Um Pix antigo expirado não pode classificar como abandonado
    # um pedido novo que ainda tem uma cobrança válida.
    pending = c.execute(
        'SELECT id,status FROM orders WHERE customer_id=? '
        'AND status IN ("awaiting_payment","review") ORDER BY id DESC LIMIT 1',
        (cid,)).fetchone()
    if pending:
        if pending['status'] == 'review':
            # O comprovante já foi enviado; agora depende de conferência humana.
            tags.append('aguardando-conferencia')
        else:
            charge = c.execute(
                'SELECT status,expires FROM pix_charges WHERE order_id=? ORDER BY id DESC LIMIT 1',
                (pending['id'],)).fetchone()
            abandoned = bool(charge and (
                charge['status'] in ('expired', 'replaced') or
                (charge['status'] == 'pending' and charge['expires'] and charge['expires'] <= now)
            ))
            tags.append('abandonou-pix' if abandoned else 'aguardando-pix')
    if not customer['ever_client'] and not bought and not trial and not orders:
        tags.append('novo')
    if c.execute('SELECT 1 FROM tickets WHERE customer_id=? AND status="open" LIMIT 1', (cid,)).fetchone():
        tags.append('suporte-aberto')
    for row in c.execute('SELECT interest FROM customer_interests WHERE customer_id=? ORDER BY interest', (cid,)):
        tags.append(row['interest'])
    for row in c.execute('SELECT channel,status FROM marketing_consents WHERE customer_id=?', (cid,)):
        if row['status'] == 'opted_in':
            tags.append('aceita-ofertas:' + row['channel'])
        elif row['status'] == 'opted_out':
            tags.append('nao-quer-ofertas:' + row['channel'])
    return tags


def labeled(tags):
    return [{'key': t, 'label': TAG_LABELS.get(t, t)} for t in tags]


def parse_filters(raw):
    """Filtros combináveis: {"tags":[...]} — todas as etiquetas precisam estar presentes (E)."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw or '{}')
        except ValueError:
            raw = {}
    if not isinstance(raw, dict):
        return []
    tags = raw.get('tags') or []
    if isinstance(tags, str):
        tags = [tags]
    if not isinstance(tags, (list, tuple, set)):
        return []
    result = []
    seen = set()
    for value in tags:
        tag = str(value).strip()[:80]
        if tag and tag not in seen:
            result.append(tag)
            seen.add(tag)
        if len(result) >= 12:
            break
    return result


def matches(c, customer, wanted_tags, now=None):
    if not wanted_tags:
        return True
    have = set(tags_for(c, customer, now))
    return all(t in have for t in wanted_tags)
