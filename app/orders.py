"""v2.5.4 · Ações de pedido compartilhadas pelo painel (Pedidos) e pelos comandos Master (#aprovar/#recusar)."""
from .db import queue, audit
from .notifications import notify
from .security import encrypt
from .email_smtp import enqueue_receipt


class OrderError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def apply_action(c, order_id, action, actor, access='', expires=''):
    """Executa a mesma transição de estado do painel. Lança OrderError em caso de conflito."""
    order = c.execute('SELECT o.*,p.tier,p.service,p.days,p.devices FROM orders o LEFT JOIN plans p ON p.id=o.plan_id WHERE o.id=?', (order_id,)).fetchone()
    if not order:
        raise OrderError(404, 'Pedido não encontrado')
    if action == 'paid' and order['status'] in ['awaiting_payment', 'review']:
        cur=c.execute('UPDATE orders SET status="paid" WHERE id=? AND status IN ("awaiting_payment","review")', (order_id,))
        if not cur.rowcount: raise OrderError(409, 'Pedido já foi processado')
        enqueue_receipt(c, order_id)
        # Compra confirmada: conta/acesso automático pelo e-mail coletado.
        from .client_area import issue_account_access_email
        customer = c.execute('SELECT * FROM customers WHERE id=?', (order['customer_id'],)).fetchone()
        if customer:
            issue_account_access_email(c, customer, f'order:{order_id}:account-access')
        from .delivery import after_payment
        delivery = after_payment(c, order_id)
        if delivery['state'] == 'delivered':
            notify(c, f'Pagamento confirmado e entregue · pedido #{order_id}', f'Valor: {order["amount"]/100:.2f}. Entrega automática liberada na Área do Cliente.')
        elif delivery['state'] == 'pending_config':
            notify(c, f'Pagamento confirmado · pedido #{order_id} pendente de configuração', 'A entrega automática está ligada, mas falta cadastrar o conteúdo de entrega do produto no painel. O cliente ainda não recebeu a entrega.')
            queue(c, order['channel'], order['peer'], '✅ Pagamento conferido! Estamos finalizando a liberação do seu produto e avisamos aqui assim que estiver na sua Área do Cliente.', kind='important')
        else:
            notify(c, f'Pagamento confirmado · pedido #{order_id}', f'Valor: {order["amount"]/100:.2f}. Confirmado manualmente pelo administrador. Falta ativar e entregar em Pedidos.')
            queue(c, order['channel'], order['peer'], '✅ Pagamento conferido! A equipe está preparando seu acesso ou renovação.', kind='important')
    elif action == 'fulfilled' and order['status'] == 'paid':
        if not access.strip() or not expires.strip():
            raise OrderError(400, 'Informe acesso/instruções e vencimento após ativar no fornecedor.')
        c.execute('UPDATE orders SET status="fulfilled" WHERE id=?', (order_id,))
        if not order['app_id']:
            c.execute('UPDATE customers SET ever_client=1,plan=?,devices=?,expires=?,access=? WHERE id=?', (order['tier'] or order['service'], order['devices'], expires, encrypt(access), order['customer_id']))
        from .delivery import record_manual_delivery
        record_manual_delivery(c, order, ('Ativação ' if order['app_id'] else 'Acesso ') + (order['tier'] or order['service'] or 'Shelby Systems'), 'Validade: ' + expires + '\n\n' + access)
        queue(c, order['channel'], order['peer'], '✅ ' + ('Ativação do aplicativo confirmada!' if order['app_id'] else 'Seu acesso está confirmado!') + '\n📅 Validade: ' + expires + '\n\n' + access + '\n\n🔐 Também ficou salvo na sua Área do Cliente.', [['access_help', '📲 Como acessar'], ['client_area', '👤 Área do Cliente'], ['support', '🛠️ Suporte']], kind='important')
    elif action == 'cancelled' and order['status'] in ['awaiting_payment', 'review']:
        c.execute('UPDATE orders SET status="cancelled" WHERE id=?', (order_id,))
        queue(c, order['channel'], order['peer'], 'O pedido foi cancelado pela equipe. Se precisar, fale com o suporte.', [['support', '🛠️ Suporte']])
    else:
        raise OrderError(409, 'Ação incompatível com o estado do pedido')
    audit(c, actor, 'order_' + action, order_id)
    return order
