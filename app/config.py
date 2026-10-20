import os
import json
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')
DATA = Path(os.getenv('DATA_DIR', str(ROOT / 'data')))
DATA.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA / 'shelby.db'
if (DATA/'runtime-secrets.json').exists():
    for key,value in json.loads((DATA/'runtime-secrets.json').read_text()).items():
        current=os.getenv(key,'')
        if current and current!='CHANGE_ME' and current!=value:
            raise RuntimeError('Chaves diferentes das preservadas no volume')
        os.environ[key]=value
PRODUCTION = os.getenv('ENVIRONMENT', 'development') == 'production'
COOKIE_SECURE = PRODUCTION or os.getenv('COOKIE_SECURE', 'false').lower() == 'true'
BASE_URL = os.getenv('BASE_URL', 'http://localhost:8000').rstrip('/')
WORKER_TOKEN = os.getenv('WORKER_TOKEN', '')
if len(WORKER_TOKEN) < 32:
    raise RuntimeError('Execute python -m app.manage init para criar .env e as chaves.')
