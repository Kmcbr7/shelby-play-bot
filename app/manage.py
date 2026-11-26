"""Ferramentas locais. Nunca chama endpoints do fornecedor."""
import argparse
import getpass
import os
import json
import secrets
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent

def prepare():
    runtime=Path(os.getenv('DATA_DIR',str(ROOT/'data')))/'runtime-secrets.json'
    if runtime.exists():
        for key,value in json.loads(runtime.read_text()).items():
            if not os.getenv(key):
                os.environ[key]=value
    if os.getenv('WORKER_TOKEN') and os.getenv('ENCRYPTION_KEY'):
        return
    from cryptography.fernet import Fernet
    path=ROOT/'.env'
    if not path.exists():
        text=(ROOT/'.env.example').read_text()
        text=text.replace('WORKER_TOKEN=','WORKER_TOKEN='+secrets.token_urlsafe(48))
        text=text.replace('ENCRYPTION_KEY=','ENCRYPTION_KEY='+Fernet.generate_key().decode())
        path.write_text(text)
        try:
            path.chmod(0o600)
        except OSError:
            pass
    from dotenv import load_dotenv
    load_dotenv(path)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['init','backup','reset-password','enable-2fa','import-clients'])
    parser.add_argument('--csv',default='')
    parser.add_argument('--email',default='')
    args=parser.parse_args()
    prepare()
    from .db import db,init_db,audit
    from .security import hash_password,encrypt
    from .config import DATA,DB_PATH
    init_db()
    if args.command=='init':
        try:
            from .private_seed import trial_urls
        except ImportError:
            trial_urls=lambda: {}
        with db() as c:
            for kind,url in trial_urls().items():
                c.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',('trial_url_'+kind,encrypt(url)))
            if c.execute('SELECT 1 FROM admins').fetchone():
                print('Administrador já criado. Configuração preservada.')
                return
            email=input('E-mail do administrador: ').strip().lower()
            password=getpass.getpass('Senha (mínimo 12 caracteres): ')
            if '@' not in email or len(password)<12:
                raise SystemExit('Use e-mail válido e senha com pelo menos 12 caracteres.')
            if password!=getpass.getpass('Repita a senha: '):
                raise SystemExit('As senhas não coincidem.')
            c.execute('INSERT INTO admins(email,password) VALUES(?,?)',(email,hash_password(password)))
        print('Administrador criado. Ative 2FA: python -m app.manage enable-2fa')
    elif args.command=='backup':
        import sqlite3
        from datetime import datetime
        dest=DATA/'backups'
        dest.mkdir(exist_ok=True)
        output=dest/('shelby-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.db')
        with sqlite3.connect(DB_PATH) as source,sqlite3.connect(output) as target:
            source.backup(target)
        print('Backup criado:',output)
        print('Guarde também .env e data/proofs em local protegido. Sem a chave, os segredos não podem ser recuperados.')
    elif args.command in ['reset-password','enable-2fa']:
        import pyotp
        email=args.email or input('E-mail administrativo: ').strip().lower()
        with db() as c:
            admin=c.execute('SELECT * FROM admins WHERE email=?',(email,)).fetchone()
            if not admin:
                raise SystemExit('Administrador não encontrado.')
            if args.command=='reset-password':
                password=getpass.getpass('Nova senha (mínimo 12): ')
                if len(password)<12:
                    raise SystemExit('Senha curta.')
                c.execute('UPDATE admins SET password=? WHERE id=?',(hash_password(password),admin['id']))
            else:
                secret=pyotp.random_base32()
                print('Adicione uma conta no seu autenticador com a chave:',secret)
                print(pyotp.TOTP(secret).provisioning_uri(email,issuer_name='Shelby Systems'))
                code=input('Código atual do autenticador: ').strip()
                if not pyotp.TOTP(secret).verify(code):
                    raise SystemExit('Código incorreto. Nada foi alterado.')
                c.execute('UPDATE admins SET totp=?,last_totp=0 WHERE id=?',(encrypt(secret),admin['id']))
            c.execute('DELETE FROM sessions WHERE admin_id=?',(admin['id'],))
            audit(c,email,args.command)
        print('Concluído. Sessões antigas encerradas.')
    elif args.command=='import-clients':
        import csv
        if not args.csv:
            raise SystemExit('Informe --csv caminho.csv')
        with open(args.csv,encoding='utf-8-sig',newline='') as f,db() as c:
            for row in csv.DictReader(f):
                phone=''.join(ch for ch in row['phone'] if ch.isdigit())
                if not 10<=len(phone)<=15:
                    raise SystemExit('Número inválido; use DDI+DDD+número.')
                c.execute('INSERT INTO customers(phone,name,ever_client,plan,expires) VALUES(?,?,1,?,?) ON CONFLICT(phone) DO UPDATE SET ever_client=1,plan=excluded.plan,expires=excluded.expires',(phone,row['name'],row.get('plan',''),row.get('expires','')))
            audit(c,'cli','clients_imported')
        print('Clientes importados e bloqueados para testes, inclusive vencidos.')

if __name__=='__main__':
    main()
