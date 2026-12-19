"""Inicia API e workers; um processo morto reinicia o serviço inteiro."""
import json
import os
import secrets
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def bootstrap():
    from cryptography.fernet import Fernet
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env')
    data=Path(os.getenv('DATA_DIR',str(ROOT/'data')))
    data.mkdir(parents=True,exist_ok=True)
    persisted=data/'runtime-secrets.json'
    saved=json.loads(persisted.read_text()) if persisted.exists() else {}
    fresh={}
    for key in ['WORKER_TOKEN','ENCRYPTION_KEY']:
        env=os.getenv(key,'')
        if env=='CHANGE_ME':
            env=''
        if saved.get(key) and env and env!=saved[key]:
            raise RuntimeError('As chaves diferem das preservadas no volume. Use as chaves originais; não altere para atualizar.')
        fresh[key]=env or saved.get(key) or (Fernet.generate_key().decode() if key=='ENCRYPTION_KEY' else secrets.token_urlsafe(48))
        os.environ[key]=fresh[key]
    Fernet(fresh['ENCRYPTION_KEY'].encode())
    if len(fresh['WORKER_TOKEN'])<32:
        raise RuntimeError('WORKER_TOKEN deve ter pelo menos 32 caracteres')
    if not persisted.exists():
        persisted.write_text(json.dumps(fresh))
        persisted.chmod(0o600)
    from app.db import db,init_db
    from app.security import hash_password
    init_db()
    with db() as c:
        if not c.execute('SELECT 1 FROM admins').fetchone():
            email=os.getenv('ADMIN_EMAIL','').strip().lower()
            password=os.getenv('ADMIN_PASSWORD','')
            if '@' not in email or len(password)<12:
                raise RuntimeError('Primeiro início: configure ADMIN_EMAIL e ADMIN_PASSWORD (mínimo 12 caracteres).')
            c.execute('INSERT INTO admins(email,password) VALUES(?,?)',(email,hash_password(password)))
            print('Administrador inicial criado. Dados preservados no volume.',flush=True)
    return data

def main():
    if len(sys.argv)>1 and 'workers/telegram/bot.py' in sys.argv:
        os.execvp(sys.argv[1],sys.argv[1:])
    data=bootstrap()
    os.environ.pop('ADMIN_PASSWORD',None)
    if len(sys.argv)>1:
        os.execvp(sys.argv[1],sys.argv[1:])
    # Apenas uma instância por volume: SQLite e sessões não suportam réplicas.
    import fcntl
    lock=open(data/'service.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    children=[]
    stopping=False
    def stop(*_):
        nonlocal stopping
        stopping=True
        for p in children:
            if p.poll() is None:
                p.terminate()
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    try:
        children.append(subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','0.0.0.0','--port','8000','--no-proxy-headers'],cwd=ROOT))
        for _ in range(90):
            if stopping or children[0].poll() is not None:
                raise RuntimeError('API não iniciou')
            try:
                with urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=1):
                    break
            except Exception:
                time.sleep(1)
        else:
            raise RuntimeError('Tempo de inicialização da API excedido')
        base=dict(os.environ,BACKEND_URL='http://127.0.0.1:8000')
        children.append(subprocess.Popen(['node','workers/whatsapp/index.js'],cwd=ROOT,env=dict(base,WORKER_DATA=str(data/'whatsapp'))))
        children.append(subprocess.Popen([sys.executable,'workers/telegram/bot.py'],cwd=ROOT,env=dict(base,WORKER_DATA=str(data/'telegram'))))
        children.append(subprocess.Popen([sys.executable,'scripts/account_supervisor.py'],cwd=ROOT,env=base))
        print('Shelby Play: API, WhatsApp e Telegram iniciados.',flush=True)
        while not stopping:
            if any(p.poll() is not None for p in children):
                raise RuntimeError('Um componente encerrou. Reiniciando o serviço completo.')
            time.sleep(1)
    finally:
        stop()
        # Graça do deploy é ~10s: dar tempo de salvar sessão/fechar o
        # Chromium, sem passar do SIGKILL do container.
        deadline=time.monotonic()+9
        for p in children:
            try:
                p.wait(timeout=max(0,deadline-time.monotonic()))
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()

if __name__=='__main__':
    try:
        main()
    except Exception as e:
        print('Falha de inicialização: '+str(e),file=sys.stderr)
        sys.exit(1)
