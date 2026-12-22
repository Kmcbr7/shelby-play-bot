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
def open_hours(monkeypatch):
    """v2.5.4: por padrão os testes rodam em horário comercial (quarta, 10h de Brasília).
    Testes de fora do horário trocam este relógio."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    monkeypatch.setattr('app.hours.now_sp',lambda:datetime(2026,10,21,10,0,tzinfo=ZoneInfo('America/Sao_Paulo')))
    yield

@pytest.fixture(autouse=True)
def clean():
    init_db()
    with db() as c:
        for table in ['email_outbox','admin_password_resets','email_attempts','customer_interests','client_password_resets','client_credentials','client_login_attempts','client_otps','client_sessions','bot_studio_versions','provider_returns','marketing_account_clock','marketing_deliveries','campaign_runs','robot_notice_reads','robot_notices','robot_banners','robot_client_profile','robot_extras','robot_credit_ledger','robot_credits','robot_credit_packs','robot_requests','robot_ownership','robot_subscriptions','robot_file_versions','robot_logs','robot_groups','robot_configs','marketing_groups','account_commands','service_accounts','marketing_campaigns','marketing_consents','marketing_suppressions','notification_reads','support_messages','connection_commands','channel_controls','sessions','admins','attempts','outbox','deliveries','orders','tickets','master_trials','trial_attempts','trials','identities','conversations','customers','events','audit','connections','apps']:
            c.execute('DELETE FROM '+table)
        c.execute('DELETE FROM robot_plans')
        from app.robot_client import upgrade as _robot_client_upgrade
        _robot_client_upgrade(c)
        c.execute("DELETE FROM settings WHERE key='telegram_token' OR key LIKE 'welcome:%' OR key LIKE 'trial_url_%'")
        for channel in ['whatsapp','telegram']:
            c.execute('INSERT INTO channel_controls(channel) VALUES(?)',(channel,))
        c.execute('UPDATE settings SET value="false" WHERE key IN ("trials_enabled","master_enabled","client_area_enabled","smtp_enabled")')
        c.execute("DELETE FROM settings WHERE key='smtp_password'")
        c.execute('UPDATE settings SET value="" WHERE key IN ("master_whatsapp_phones","master_telegram_ids")')
        # v2.5.3: cada teste começa com a IA desligada e sem chave.
        c.execute("DELETE FROM settings WHERE key IN ('support_ai_key','support_ai_provider') OR key LIKE 'ai_usage:%'")
        c.execute('UPDATE settings SET value="false" WHERE key IN ("support_ai_enabled","support_ai_while_waiting")')
        c.execute('UPDATE settings SET value="6" WHERE key="support_ai_max_rounds"')
        c.execute('UPDATE settings SET value="true" WHERE key="notify_connected_number"')
        c.execute('UPDATE settings SET value="" WHERE key IN ("support_ai_knowledge","admin_telegram_peer","support_ai_model")')
        from app.hours import DEFAULT_JSON
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_hours_json",?)',(DEFAULT_JSON,))
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_min_attempts","2")')
        from app.support_ai import DEFAULT_INSTRUCTIONS
        c.execute('INSERT OR REPLACE INTO settings VALUES("support_ai_instructions",?)',(DEFAULT_INSTRUCTIONS,))
        c.execute("DELETE FROM settings WHERE key LIKE 'blocked_notice:%'")
        # Conta automática/e-mail: cada teste começa sem Brevo/Pix do anterior.
        c.execute("DELETE FROM settings WHERE key IN ('brevo_api_key','brevo_from_email','brevo_from_name','smtp_host','smtp_username','smtp_from_email','smtp_from_name')")
        c.execute('UPDATE settings SET value="" WHERE key IN ("email_method","pix_key","pix_name","pix_bank")')
        c.execute('UPDATE settings SET value="true" WHERE key IN ("email_receipt_enabled","email_recovery_enabled")')
    yield
