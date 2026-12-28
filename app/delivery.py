"""Entrega automática de produtos após pagamento confirmado.

Regra aprovada por Káryston: pagamento confirmado/liberação válida entrega
sozinho na Área do Cliente (cofre principal), avisa no chat e também enfileira uma cópia da entrega por e-mail. Produto sem conteúdo/configuração de entrega cadastrada NÃO finge
entrega: fica pendente de configuração, com estado claro no Master.
App TV terceirizado e plano novo mantêm o desenho aprovado (ele ativa no
fornecedor e confirma; o sistema entrega). Renovação de cliente com acesso
ativo estende a validade e entrega automaticamente.
Tudo idempotente por pedido: uma entrega por order_id, sem duplicar.
"""
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .db import queue, audit
from .security import encrypt, decrypt

TZ = ZoneInfo('America/Sao_Paulo')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS deliveries(
 order_id INTEGER PRIMARY KEY REFERENCES orders(id),
 customer_id INTEGER REFERENCES customers(id),
 title TEXT DEFAULT '',
 content TEXT DEFAULT '',
 status TEXT DEFAULT 'pending_config',
 detail TEXT DEFAULT '',
 created REAL,
 delivered_at REAL DEFAULT 0);
'''

LABELS = {
    'delivered': 'Entregue automaticamente',
    'pending_config': 'Pendente de configuração de entrega',
    'manual_activation': 'Aguardando ativação manual',
    'manual_supplier': 'Aguardando ativação no fornecedor',
}


def upgrade(c):
    c.executescript(SCHEMA)
    cols = {r['name'] for r in c.execute('PRAGMA table_info(apps)')}
    if 'delivery_mode' not in cols:
        c.execute("ALTER TABLE apps ADD COLUMN delivery_mode TEXT DEFAULT 'manual'")
    if 'delivery_content' not in cols:
        c.execute("ALTER TABLE apps ADD COLUMN delivery_content TEXT DEFAULT ''")


def _record(c, order, title, content, status, detail=''):
    """Uma entrega por pedido. Retorna True só na primeira gravação."""
    cur = c.execute(
        'INSERT OR IGNORE INTO deliveries(order_id,customer_id,title,content,status,detail,created,delivered_at)'
        ' VALUES(?,?,?,?,?,?,?,?)',
        (order['id'], order['customer_id'], title, encrypt(content) if content else '',
         status, detail, time.time(), time.time() if status == 'delivered' else 0))
    return bool(cur.rowcount)


def _parse_expiry(value):
    value = str(value or '').strip()
    for fmt in ('%d/%m/%Y %H:%M:%S', '%d/%m/%Y', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=TZ)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=TZ)
    except ValueError:
        return None


def _deliver(c, order, title, content, chat_text):
    """Marca entregue no cofre + pedido fulfilled + aviso no chat. Idempotente."""
    first = _record(c, order, title, content, 'delivered')
    if not first:
        # Já existia registro (ex.: pendente): só promove se ainda não entregue.
        cur = c.execute(
            "UPDATE deliveries SET title=?,content=?,status='delivered',detail='',delivered_at=?"
            " WHERE order_id=? AND status<>'delivered'",
            (title, encrypt(content), time.time(), order['id']))
        if not cur.rowcount:
            return False
    c.execute("UPDATE orders SET status='fulfilled' WHERE id=? AND status='paid'", (order['id'],))
    queue(c, order['channel'], order['peer'], chat_text,
          [['client_area', '👤 Área do Cliente'], ['support', '🛠️ Suporte']], kind='important')
    from .email_smtp import enqueue_delivery
    enqueue_delivery(c, order['id'], title, content)
    audit(c, 'system', 'order_auto_delivered', order['id'])
    return True


def after_payment(c, order_id):
    """Chamado logo após o pedido virar 'paid' (manual ou Pix automático).

    Retorna dict com state: delivered | pending_config | manual_activation |
    manual_supplier, e a mensagem certa para o cliente/Master. Não envia
    e-mail (recibo e conta automática seguem nos chamadores)."""
    order = c.execute(
        'SELECT o.*,p.tier,p.service,p.days,p.devices FROM orders o'
        ' LEFT JOIN plans p ON p.id=o.plan_id WHERE o.id=?', (order_id,)).fetchone()
    if not order or order['status'] not in ('paid', 'fulfilled'):
        return {'state': 'ignored'}
    existing = c.execute('SELECT status FROM deliveries WHERE order_id=?', (order_id,)).fetchone()
    if existing and existing['status'] == 'delivered':
        return {'state': 'delivered', 'already': True}
    customer = c.execute('SELECT * FROM customers WHERE id=?', (order['customer_id'],)).fetchone()

    # 1) Produto digital: só libera conteúdo após o pedido estar efetivamente pago.
    if order['product_id']:
        product = c.execute('SELECT * FROM products WHERE id=?', (order['product_id'],)).fetchone()
        if not product:
            _record(c, order, 'Produto digital', '', 'pending_config',
                    'Produto não encontrado no catálogo; pagamento confirmado, entrega requer conferência.')
            return {'state': 'pending_config', 'title': 'Produto digital'}
        if (product['delivery_mode'] or 'manual') != 'automatic':
            _record(c, order, product['name'], '', 'manual_activation',
                    'Pagamento confirmado; entrega configurada para processamento manual.')
            return {'state': 'manual_activation', 'title': product['name']}
        try:
            content = decrypt(product['delivery_content']).strip() if product['delivery_content'] else ''
        except Exception:
            content = ''
        if product['link_url']:
            content = (content + '\\n\\n' if content else '') + 'Link de acesso: ' + product['link_url']
        if not content:
            _record(c, order, product['name'], '', 'pending_config',
                    'Pagamento confirmado, mas o conteúdo/link de entrega não está cadastrado.')
            return {'state': 'pending_config', 'title': product['name']}
        _deliver(c, order, product['name'], content,
                 f"✅ Pagamento confirmado e entrega liberada!\\n\\n{product['name']} já está na sua Área do Cliente, no cofre de entregas.\\nGuarde esse acesso para consultar quando precisar.")
        return {'state': 'delivered', 'title': product['name']}

    # 2) Produto/aplicativo com entrega automática configurada por ele.
    if order['app_id']:
        app = c.execute('SELECT * FROM apps WHERE id=?', (order['app_id'],)).fetchone()
        content = ''
        if app and (app['delivery_mode'] or 'manual') == 'automatic' and app['delivery_content']:
            try:
                content = decrypt(app['delivery_content']).strip()
            except Exception:
                content = ''
        if app and content:
            title = f"{app['name']} · licença {app['validity']}"
            body = content + (f"\n\n{app['instructions']}" if app['instructions'] else '')
            _deliver(c, order, title, body,
                     f"✅ Entrega liberada! Seu {app['name']} já está na sua Área do Cliente, no cofre de entregas.\n"
                     'Guarde esse acesso: ele fica salvo lá para você consultar quando precisar.')
            return {'state': 'delivered', 'title': title}
        if app and (app['delivery_mode'] or 'manual') == 'automatic':
            _record(c, order, app['name'], '', 'pending_config',
                    'Entrega automática ligada, mas sem conteúdo cadastrado no aplicativo.')
            return {'state': 'pending_config', 'title': app['name']}
        _record(c, order, app['name'] if app else 'Aplicativo', '', 'manual_activation',
                'Ativação manual com os dados do dispositivo enviados pelo cliente.')
        return {'state': 'manual_activation', 'title': app['name'] if app else 'Aplicativo'}

    # 2) Renovação de cliente com acesso ativo: estende e entrega sozinho.
    if (order['purpose'] == 'renewal' and customer and customer['ever_client']
            and customer['access'] and order['days']):
        current = _parse_expiry(customer['expires'])
        base = max(datetime.now(TZ), current) if current else datetime.now(TZ)
        new_expiry = base + timedelta(days=int(order['days']))
        new_label = new_expiry.strftime('%d/%m/%Y')
        try:
            access = decrypt(customer['access'])
        except Exception:
            access = ''
        c.execute('UPDATE customers SET expires=?,devices=? WHERE id=?',
                  (new_label, order['devices'] or customer['devices'], customer['id']))
        title = f"Renovação {order['tier'] or order['service'] or 'Shelby Systems'} · {order['days']} dias"
        body = f'Validade renovada até {new_label}.' + (f'\n\nSeu acesso:\n{access}' if access else '')
        _deliver(c, order, title, body,
                 f'✅ Renovação liberada automaticamente! Sua validade agora vai até {new_label}.\n'
                 'O comprovante da entrega ficou salvo na sua Área do Cliente.')
        return {'state': 'delivered', 'title': title, 'expires': new_label}

    # 3) Plano novo (TV terceirizado): ele ativa no fornecedor e confirma.
    _record(c, order, order['tier'] or order['service'] or 'Plano Shelby Systems', '',
            'manual_supplier', 'Aguardando ativação no fornecedor e confirmação no painel.')
    return {'state': 'manual_supplier', 'title': order['tier'] or order['service'] or 'Plano'}


def record_manual_delivery(c, order, title, content):
    """Entrega confirmada por ele (fornecedor/ativação) também cai no cofre."""
    first = _record(c, order, title, content, 'delivered')
    if not first:
        c.execute("UPDATE deliveries SET title=?,content=?,status='delivered',detail='',delivered_at=?"
                  ' WHERE order_id=?', (title, encrypt(content), time.time(), order['id']))
    from .email_smtp import enqueue_delivery
    enqueue_delivery(c, order['id'], title, content)


def vault(c, customer_id, limit=20):
    """Entregas do cliente para a Área do Cliente (cofre principal)."""
    rows = c.execute(
        'SELECT order_id,title,content,status,detail,created,delivered_at FROM deliveries'
        ' WHERE customer_id=? ORDER BY order_id DESC LIMIT ?', (customer_id, limit)).fetchall()
    out = []
    for r in rows:
        content = ''
        if r['status'] == 'delivered' and r['content']:
            try:
                content = decrypt(r['content'])
            except Exception:
                content = ''
        out.append({'order_id': r['order_id'], 'title': r['title'], 'content': content,
                    'status': r['status'], 'status_label': LABELS.get(r['status'], r['status']),
                    'created': r['created'], 'delivered_at': r['delivered_at']})
    return out
