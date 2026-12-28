import sqlite3
import secrets
import json
import time
from contextlib import contextmanager
from .config import DB_PATH

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    with db() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY, email TEXT UNIQUE, password TEXT, totp TEXT, last_totp INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, csrf TEXT, admin_id INTEGER, expires REAL);
        CREATE TABLE IF NOT EXISTS attempts(key TEXT PRIMARY KEY, failures INTEGER DEFAULT 0, until REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, phone TEXT UNIQUE, name TEXT NOT NULL, ever_client INTEGER DEFAULT 0, plan TEXT DEFAULT '', expires TEXT DEFAULT '', access TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS identities(channel TEXT, peer TEXT, customer_id INTEGER REFERENCES customers(id), PRIMARY KEY(channel,peer));
        CREATE TABLE IF NOT EXISTS conversations(channel TEXT, peer TEXT, state TEXT DEFAULT '{}', last_seen REAL, paused INTEGER DEFAULT 0, PRIMARY KEY(channel,peer));
        CREATE TABLE IF NOT EXISTS events(channel TEXT, event_id TEXT, PRIMARY KEY(channel,event_id));
        CREATE TABLE IF NOT EXISTS trials(id INTEGER PRIMARY KEY, customer_id INTEGER UNIQUE REFERENCES customers(id), kind TEXT, status TEXT, response TEXT DEFAULT '', expires TEXT DEFAULT '', created REAL);
        CREATE TABLE IF NOT EXISTS trial_attempts(id INTEGER PRIMARY KEY, trial_id INTEGER REFERENCES trials(id), kind TEXT, status TEXT, created REAL, finished REAL DEFAULT 0, detail TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS master_trials(id INTEGER PRIMARY KEY, channel TEXT, peer TEXT, verified_phone TEXT DEFAULT '', kind TEXT, status TEXT, response TEXT DEFAULT '', expires TEXT DEFAULT '', context TEXT DEFAULT '{}', created REAL, finished REAL DEFAULT 0, detail TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY, service TEXT, devices INTEGER, days INTEGER, price INTEGER, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id), channel TEXT, peer TEXT, plan_id INTEGER REFERENCES plans(id), adult INTEGER DEFAULT 0, purpose TEXT, amount INTEGER, status TEXT DEFAULT 'awaiting_payment', proof TEXT DEFAULT '', created REAL);
        CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, customer_id INTEGER, channel TEXT, peer TEXT, category TEXT, summary TEXT, status TEXT DEFAULT 'open', created REAL);
        CREATE TABLE IF NOT EXISTS apps(id INTEGER PRIMARY KEY, name TEXT, price INTEGER, validity TEXT, brands TEXT, instructions TEXT, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, category TEXT NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', price INTEGER NOT NULL DEFAULT 0, product_type TEXT NOT NULL DEFAULT 'paid', image_url TEXT NOT NULL DEFAULT '', link_url TEXT NOT NULL DEFAULT '', delivery_mode TEXT NOT NULL DEFAULT 'manual', delivery_content TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_products_category_active ON products(category,active,name);

        CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, channel TEXT, peer TEXT, payload TEXT, status TEXT DEFAULT 'pending', available REAL DEFAULT 0, attempts INTEGER DEFAULT 0, created REAL);
        CREATE TABLE IF NOT EXISTS connections(channel TEXT PRIMARY KEY, status TEXT, qr TEXT DEFAULT '', updated REAL);
        CREATE TABLE IF NOT EXISTS channel_controls(channel TEXT PRIMARY KEY, enabled INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS connection_commands(id INTEGER PRIMARY KEY, channel TEXT, action TEXT, status TEXT DEFAULT 'pending', created REAL, claimed REAL DEFAULT 0, message TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, actor TEXT, action TEXT, target TEXT, created REAL);
        ''')
        examples = [
            (900101,'bases_apps','EXEMPLO — Smart Tools','Exemplo demonstrativo de aplicativo gratuito. Substitua pelos dados reais antes de publicar.',0,'free'),
            (900102,'bases_apps','EXEMPLO — Media Player Plus','Exemplo demonstrativo de aplicativo pago. Substitua pelos dados reais antes de publicar.',2900,'paid'),
            (900103,'ready_flows','EXEMPLO — Automação WhatsApp','Exemplo demonstrativo de fluxo pronto para WhatsApp.',4900,'paid'),
            (900104,'ready_flows','EXEMPLO — Fluxo de Integração','Exemplo demonstrativo de integração entre ferramentas.',3900,'paid'),
            (900105,'courses_ebooks','EXEMPLO — Programação do Zero','Exemplo demonstrativo de material digital.',2900,'paid'),
            (900106,'courses_ebooks','EXEMPLO — Guia de Inteligência Artificial','Exemplo demonstrativo de eBook.',1900,'paid'),
            (900107,'ai_prompts','EXEMPLO — Prompts para Negócios','Exemplo demonstrativo de coleção de prompts.',1500,'paid'),
            (900108,'ai_prompts','EXEMPLO — Prompts Criativos','Exemplo demonstrativo de coleção de prompts.',1200,'paid'),
            (900109,'scripts','EXEMPLO — Script de Organização','Exemplo demonstrativo de script.',2500,'paid'),
            (900110,'scripts','EXEMPLO — Script de Integração API','Exemplo demonstrativo de integração por API.',3500,'paid'),
        ]
        for example in examples:
            c.execute('INSERT OR IGNORE INTO products(id,category,name,description,price,product_type,active,created) VALUES(?,?,?,?,?,?,0,?)',(*example,time.time()))
        c.executescript('''CREATE TABLE IF NOT EXISTS notification_reads(admin_id INTEGER, item_key TEXT, PRIMARY KEY(admin_id,item_key)); CREATE TABLE IF NOT EXISTS support_messages(id INTEGER PRIMARY KEY, ticket_id INTEGER REFERENCES tickets(id) ON DELETE CASCADE, direction TEXT, text TEXT, created REAL);''')
        from .provider_returns import SCHEMA as RETURN_SCHEMA
        c.executescript(RETURN_SCHEMA)
        from .marketing import SCHEMA
        c.executescript(SCHEMA)
        from .instances import SCHEMA as INSTANCE_SCHEMA
        c.executescript(INSTANCE_SCHEMA)
        from .campaign_delivery import SCHEMA as DELIVERY_SCHEMA
        c.executescript(DELIVERY_SCHEMA)
        from .payments import SCHEMA as PAYMENT_SCHEMA
        c.executescript(PAYMENT_SCHEMA)
        from .studio import SCHEMA as STUDIO_SCHEMA, upgrade as studio_upgrade
        c.executescript(STUDIO_SCHEMA)
        studio_upgrade(c)
        from .client_area import SCHEMA as CLIENT_SCHEMA, upgrade as client_upgrade
        c.executescript(CLIENT_SCHEMA)
        client_upgrade(c)
        from .email_smtp import SCHEMA as EMAIL_SCHEMA, DEFAULTS as EMAIL_DEFAULTS
        c.executescript(EMAIL_SCHEMA)
        for key,value in EMAIL_DEFAULTS.items():
            c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(key,value))
        from .segmentation import SCHEMA as SEG_SCHEMA, upgrade as seg_upgrade
        c.executescript(SEG_SCHEMA)
        seg_upgrade(c)
        from .tutorials import SCHEMA as TUTORIAL_SCHEMA
        c.executescript(TUTORIAL_SCHEMA)
        from .robots import SCHEMA as ROBOT_SCHEMA, upgrade as robot_upgrade
        c.executescript(ROBOT_SCHEMA)
        robot_upgrade(c)
        from .robot_client import upgrade as robot_client_upgrade
        robot_client_upgrade(c)
        from .delivery import upgrade as delivery_upgrade
        delivery_upgrade(c)
        _account_columns={r["name"] for r in c.execute("PRAGMA table_info(service_accounts)")}
        for _col,_definition in [("pair_code","TEXT DEFAULT ''"),("pair_created","REAL DEFAULT 0")]:
            if _col not in _account_columns:
                c.execute(f"ALTER TABLE service_accounts ADD COLUMN {_col} {_definition}")
        if "phone" not in {r["name"] for r in c.execute("PRAGMA table_info(account_commands)")}:
            c.execute("ALTER TABLE account_commands ADD COLUMN phone TEXT DEFAULT ''")
        if "worker_epoch" not in {r["name"] for r in c.execute("PRAGMA table_info(service_accounts)")}:c.execute("ALTER TABLE service_accounts ADD COLUMN worker_epoch INTEGER DEFAULT 0")
        _runs={r["name"] for r in c.execute("PRAGMA table_info(campaign_runs)")}
        for _col in ("humanize","warmup","optout_guard","repeat_days","cycles"):
            if _col not in _runs:c.execute(f"ALTER TABLE campaign_runs ADD COLUMN {_col} INTEGER DEFAULT 0")
        if "kind" not in {r["name"] for r in c.execute("PRAGMA table_info(marketing_groups)")} :c.execute("ALTER TABLE marketing_groups ADD COLUMN kind TEXT DEFAULT 'group'")
        if "marketing_since" not in {r["name"] for r in c.execute("PRAGMA table_info(service_accounts)")}:c.execute("ALTER TABLE service_accounts ADD COLUMN marketing_since REAL DEFAULT 0")
        if "kind" not in {r["name"] for r in c.execute("PRAGMA table_info(outbox)")}:c.execute("ALTER TABLE outbox ADD COLUMN kind TEXT DEFAULT 'attendance'")
        if "connection_id" not in {r["name"] for r in c.execute("PRAGMA table_info(outbox)")} :c.execute("ALTER TABLE outbox ADD COLUMN connection_id INTEGER DEFAULT 0")
        columns={r['name'] for r in c.execute('PRAGMA table_info(connections)')}
        for name,definition in [('qr_created','REAL DEFAULT 0'),('identity',"TEXT DEFAULT ''"),('detail',"TEXT DEFAULT ''"),('pair_code',"TEXT DEFAULT ''"),('pair_created','REAL DEFAULT 0')]:
            if name not in columns:
                c.execute(f'ALTER TABLE connections ADD COLUMN {name} {definition}')
        if 'phone' not in {r['name'] for r in c.execute('PRAGMA table_info(connection_commands)')}:
            c.execute("ALTER TABLE connection_commands ADD COLUMN phone TEXT DEFAULT ''")
        if 'attendance' not in {row['name'] for row in c.execute('PRAGMA table_info(channel_controls)')}:
            c.execute('ALTER TABLE channel_controls ADD COLUMN attendance INTEGER DEFAULT 1')
        for channel in ['whatsapp','telegram']:
            c.execute('INSERT OR IGNORE INTO channel_controls(channel) VALUES(?)',(channel,))
        upgrades = {
            'admins': [('display_name', "TEXT DEFAULT 'Administrador'"), ('avatar', "TEXT DEFAULT 'homem1'")],
            'customers': [('blocked','INTEGER DEFAULT 0'),('archived','INTEGER DEFAULT 0'),('email', "TEXT DEFAULT ''"), ('contact_phone', "TEXT DEFAULT ''"), ('devices', 'INTEGER DEFAULT 1'), ('telegram_username', "TEXT DEFAULT ''")],
            'plans': [('tier', "TEXT DEFAULT ''")],
            'apps': [('store_url', "TEXT DEFAULT ''"), ('license_type', "TEXT DEFAULT 'paid'"), ('trial_days', 'INTEGER DEFAULT 0'), ('trial_kinds', "TEXT DEFAULT ''")],
            'orders': [('archived', 'INTEGER DEFAULT 0'), ('app_id', 'INTEGER REFERENCES apps(id)'), ('product_id', 'INTEGER REFERENCES products(id)'), ('activation_data', "TEXT DEFAULT ''")],
            'tickets': [('assumed', 'INTEGER DEFAULT 0'), ('offline', 'INTEGER DEFAULT 0'), ('recado', "TEXT DEFAULT ''"), ('brief', "TEXT DEFAULT ''"), ('notified', 'REAL DEFAULT 0'), ('notice_pending', 'INTEGER DEFAULT 0')],
            'trials': [('plan_id', 'INTEGER'), ('context', "TEXT DEFAULT '{}'" ), ('archived', 'INTEGER DEFAULT 0')]
        }
        for table, fields in upgrades.items():
            existing = {r['name'] for r in c.execute(f'PRAGMA table_info({table})')}
            for name, definition in fields:
                if name not in existing:
                    c.execute(f'ALTER TABLE {table} ADD COLUMN {name} {definition}')
        if not setting(c, 'flow_v2_migrated'):
            c.execute("UPDATE plans SET tier=CASE WHEN devices=1 THEN 'Start' ELSE 'Premium' END WHERE service='Completo' AND tier='' ")
            for tier, devices in [('Start',1), ('Premium',1), ('Premium',2), ('Family',3), ('Family',4)]:
                for days in [30,90,180,365]:
                    if not c.execute('SELECT 1 FROM plans WHERE tier=? AND devices=? AND days=?',(tier,devices,days)).fetchone():
                        price = 3500 if (tier,devices,days)==('Start',1,30) else 0
                        c.execute('INSERT INTO plans(service,tier,devices,days,price,active) VALUES(?,?,?,?,?,?)',('Completo',tier,devices,days,price,int(price>0)))
            c.execute("INSERT INTO settings VALUES('flow_v2_migrated','true')")
        defaults = {'pix_key':'','pix_name':'','pix_bank':'','support_group_url':'','admin_telegram_peer':'','support_ai_enabled':'false','support_ai_model':'gpt-4.1-mini','support_ai_daily_limit':'20','support_ai_instructions':'','support_phone':'','trials_enabled':'false', 'external_bridge_enabled':'false', 'provider_response':'text', 'provider_success_regex':r'Usuário:\s*\S+', 'provider_user_field':'username', 'provider_password_field':'password', 'provider_message_field':'message', 'provider_expiry_field':'expires_at', 'provider_expiry_format':'%d/%m/%Y %H:%M:%S', 'provider_expiry_regex':r'Vencimento:\s*([^\n]+)', 'provider_method':'GET'}
        for key, value in defaults.items():
            c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(key,value))
        for key,value in [('payment_provider','manual'),('pix_expiration_minutes','30'),('renewal_reminders_enabled','false'),('backup_telegram_enabled','false')]:
            c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(key,value))
        for key,value in [('master_enabled','false'),('master_whatsapp_phones',''),('master_telegram_ids',''),('ticket_resolved_message','')]:
            c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(key,value))
        # v2.5.3 · Assistente IA Shelby. Instalações com chave já salva continuam na OpenAI.
        from .support_ai import DEFAULT_INSTRUCTIONS, OLD_DEFAULT_INSTRUCTIONS, V253_DEFAULT_INSTRUCTIONS, PREVIOUS_DEFAULT_INSTRUCTIONS
        if not setting(c,'support_ai_provider'):
            c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',('support_ai_provider','openai' if setting(c,'support_ai_key') else 'gemini'))
        for key,value in [('support_ai_knowledge',''),('support_ai_max_rounds','6'),('support_ai_while_waiting','false'),('notify_connected_number','true')]:
            c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(key,value))
        # v2.5.4 · Horário da equipe configurável e mínimo de tentativas da IA antes de atender insistência.
        from .hours import DEFAULT_JSON as HOURS_DEFAULT
        for key,value in [('support_hours_json',HOURS_DEFAULT),('support_ai_min_attempts','2')]:
            c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',(key,value))
        # Instruções só são trocadas se o dono nunca as editou (vazias ou padrão de versões anteriores).
        if setting(c,'support_ai_instructions') in ('',OLD_DEFAULT_INSTRUCTIONS,V253_DEFAULT_INSTRUCTIONS,PREVIOUS_DEFAULT_INSTRUCTIONS):
            c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('support_ai_instructions',DEFAULT_INSTRUCTIONS))

def setting(c, key, default=''):
    row = c.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
    return row['value'] if row else default

def audit(c, actor, action, target=''):
    c.execute('INSERT INTO audit(actor,action,target,created) VALUES(?,?,?,?)',(actor,action,str(target),time.time()))

def queue(c, channel, peer, text, options=None, contact=False, media=None, kind=None):
    connection_id=0
    if peer.startswith('conn:'):
        _,value,peer=peer.split(':',2);connection_id=int(value)
    payload = {'text':text, 'options': options or [], 'request_contact':contact}
    if kind:payload['kind']=kind
    if media is not None:payload.update(media=media,media_id=secrets.token_hex(16))
    c.execute('INSERT INTO outbox(channel,peer,payload,created,connection_id) VALUES(?,?,?,?,?)',(channel,peer,json.dumps(payload,ensure_ascii=False),time.time(),connection_id))
