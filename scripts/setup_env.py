"""Gera chaves locais, sem dependências e sem acessar serviços externos."""
import base64
import secrets
from pathlib import Path
root=Path(__file__).resolve().parents[1]
path=root/'.env'
if path.exists():
    print('.env já existe; nada foi sobrescrito.')
else:
    text=(root/'.env.example').read_text()
    text=text.replace('WORKER_TOKEN=CHANGE_ME','WORKER_TOKEN='+secrets.token_urlsafe(48))
    text=text.replace('ENCRYPTION_KEY=CHANGE_ME','ENCRYPTION_KEY='+base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
    path.write_text(text)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    print('.env criado com chaves aleatórias. Não compartilhe esse arquivo.')
