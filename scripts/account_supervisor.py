"""Supervisor de contas adicionais. Sessões por ID; falhas isoladas do serviço principal."""
import os,shutil,signal,subprocess,sys,time
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]
BASE=os.getenv('BACKEND_URL','http://127.0.0.1:8000').rstrip('/')
AUTH={'Authorization':'Bearer '+os.environ['WORKER_TOKEN']}
def main():
 children={};versions={};retry={};seen_accounts=set();stopping=False
 def stop(*_):
  nonlocal stopping
  stopping=True
 signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
 try:
  with httpx.Client(timeout=10) as client:
   while not stopping:
    try:
     response=client.get(BASE+'/internal/accounts',headers=AUTH);response.raise_for_status()
     rows=response.json();current_ids={r['id'] for r in rows}
     # Robô apagado no painel: encerra só o worker dele e limpa só
     # accounts/<id>. Nunca mexe no volume inteiro nem em outra conta.
     for absent_id in list(children):
      if absent_id in current_ids or absent_id not in seen_accounts:continue
      proc=children.pop(absent_id,None);versions.pop(absent_id,None);retry.pop(absent_id,None)
      try:
       if proc and proc.poll() is None:
        proc.terminate()
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
      except Exception:pass
      try:
       accounts_dir=(Path(os.environ.get('DATA_DIR',str(ROOT/'data')))/'accounts').resolve()
       target=(accounts_dir/str(absent_id)).resolve()
       if target.parent==accounts_dir and target.exists():shutil.rmtree(target)
      except Exception:pass
     seen_accounts.update(current_ids)
     for r in rows:
      id=r['id'];p=children.get(id)
      if p and p.poll() is None and versions.get(id)!=r['worker_epoch']:
       p.terminate()
       try:p.wait(timeout=8)
       except subprocess.TimeoutExpired:p.kill();p.wait()
       retry[id]=0
      if p and p.poll() is None:continue
      if time.time()<retry.get(id,0):continue
      retry[id]=time.time()+15;versions[id]=r['worker_epoch']
      data=Path(os.environ.get('DATA_DIR',str(ROOT/'data')))/'accounts'/str(id);data.mkdir(parents=True,exist_ok=True)
      env=dict(os.environ,CONNECTION_ID=str(id),WORKER_DATA=str(data),WA_SESSION='shelby-account-'+str(id),TELEGRAM_BOT_TOKEN='')
      cmd=['node','workers/whatsapp/index.js'] if r['channel']=='whatsapp' else [sys.executable,'workers/telegram/bot.py']
      children[id]=subprocess.Popen(cmd,cwd=ROOT,env=env)
    except Exception:print('Supervisor de contas: backend indisponível; nova tentativa.',flush=True)
    # Dormir em passos curtos: no deploy, o SIGTERM precisa chegar aos
    # workers na hora, para eles salvarem a sessão e fecharem o Chromium
    # antes do SIGKILL do container (matar no meio derruba a sessão).
    for _ in range(12):
     if stopping:break
     time.sleep(0.25)
 finally:
  for p in children.values():
   if p.poll() is None:p.terminate()
  deadline=time.monotonic()+8
  for p in children.values():
   try:p.wait(timeout=max(0,deadline-time.monotonic()))
   except subprocess.TimeoutExpired:p.kill();p.wait()
if __name__=='__main__':main()
