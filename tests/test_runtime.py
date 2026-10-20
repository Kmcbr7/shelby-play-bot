import json
import os
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def test_bootstrap_persists_keys_and_does_not_replace_admin(tmp_path):
    env=dict(os.environ,DATA_DIR=str(tmp_path),ADMIN_EMAIL='novo@example.com',ADMIN_PASSWORD='senha-inicial-12345',WORKER_TOKEN='',ENCRYPTION_KEY='')
    code="from scripts.start_all import bootstrap; bootstrap()"
    r=subprocess.run([sys.executable,'-c',code],env=env,cwd=ROOT,capture_output=True,text=True)
    assert r.returncode==0,r.stderr
    original=json.loads((tmp_path/'runtime-secrets.json').read_text())
    env['ADMIN_PASSWORD']='outra-senha-12345'
    r=subprocess.run([sys.executable,'-c',code],env=env,cwd=ROOT,capture_output=True,text=True)
    assert r.returncode==0,r.stderr
    assert json.loads((tmp_path/'runtime-secrets.json').read_text())==original
    import sqlite3
    from app.security import verify_password
    password=sqlite3.connect(tmp_path/'shelby.db').execute('SELECT password FROM admins').fetchone()[0]
    assert verify_password('senha-inicial-12345',password)
    env['ENCRYPTION_KEY']='different'
    r=subprocess.run([sys.executable,'-c',code],env=env,cwd=ROOT,capture_output=True,text=True)
    assert r.returncode!=0 and 'chaves diferem' in r.stderr
