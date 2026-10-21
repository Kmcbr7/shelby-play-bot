import os
import tempfile
from cryptography.fernet import Fernet

os.environ['DATA_DIR']=tempfile.mkdtemp(prefix='shelby-tests-')
os.environ['WORKER_TOKEN']='test-worker-token-with-more-than-32-characters'
os.environ['ENCRYPTION_KEY']=Fernet.generate_key().decode()
os.environ['BASE_URL']='http://testserver'
os.environ['ENVIRONMENT']='development'

import pytest
from app.db import db,init_db

@pytest.fixture(autouse=True)
def clean():
    init_db()
    with db() as c:
        for table in ['client_otps','client_sessions','bot_studio_versions','provider_returns','marketing_account_clock','marketing_deliveries','campaign_runs','marketing_groups','account_commands','service_accounts','marketing_campaigns','marketing_consents','marketing_suppressions','notification_reads','support_messages','connection_commands','channel_controls','sessions','admins','attempts','outbox','orders','tickets','master_trials','trial_attempts','trials','identities','conversations','customers','events','audit','connections','apps']:
            c.execute('DELETE FROM '+table)
        c.execute("DELETE FROM settings WHERE key='telegram_token' OR key LIKE 'welcome:%' OR key LIKE 'trial_url_%'")
        for channel in ['whatsapp','telegram']:
            c.execute('INSERT INTO channel_controls(channel) VALUES(?)',(channel,))
        c.execute('UPDATE settings SET value="false" WHERE key IN ("trials_enabled","master_enabled","client_area_enabled")')
        c.execute('UPDATE settings SET value="" WHERE key IN ("master_whatsapp_phones","master_telegram_ids")')
        # v2.5.3: cada teste começa com a IA desligada e sem chave.
        c.execute("DELETE FROM settings WHERE key IN ('support_ai_key','support_ai_provider') OR key LIKE 'ai_usage:%'")
        c.execute('UPDATE settings SET value="false" WHERE key IN ("support_ai_enabled","support_ai_while_waiting")')
        c.execute('UPDATE settings SET value="6" WHERE key="support_ai_max_rounds"')
        c.execute('UPDATE settings SET value="true" WHERE key="notify_connected_number"')
        c.execute('UPDATE settings SET value="" WHERE key IN ("support_ai_knowledge","admin_telegram_peer","support_ai_model")')
    yield
