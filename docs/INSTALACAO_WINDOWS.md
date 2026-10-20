# Instalação no Windows

## Recomendado: Docker Desktop

1. Instale Docker Desktop com WSL2 e abra o programa. Espere aparecer que o Docker está funcionando.
2. Extraia o ZIP. Entre na pasta SHELBY_PLAY_PREMIUM, a que contém docker-compose.yml.
3. Clique na barra de endereço do Explorador, digite powershell e pressione Enter.
4. Gere as chaves locais (Python 3.12+):

```powershell
python scripts/setup_env.py
```

Se não tiver Python no computador, use esta alternativa no mesmo diretório:

```powershell
docker run --rm -v "${PWD}:/work" -w /work python:3.12-slim python scripts/setup_env.py
```

5. Crie a imagem e o administrador:

```powershell
docker compose build api
docker compose run --rm api python -m app.manage init
```

O comando pede seu e-mail e uma senha com pelo menos 12 caracteres. Ao digitar a senha, nada aparece na tela: isso é normal.

6. Inicie o painel:

```powershell
docker compose up -d api
```

7. Abra http://localhost:8000 e entre com o acesso criado.
8. No painel, configure sua chave Pix e nome do recebedor. Cadastre/importе seus clientes atuais e vencidos antes de ativar testes.
9. Inicie WhatsApp:

```powershell
docker compose --profile whatsapp up -d whatsapp
```

Em Conexões, leia o QR Code com o WhatsApp do número usado no atendimento. O primeiro build demora porque instala Chromium.

10. Para Telegram, edite .env no Bloco de Notas, preencha TELEGRAM_BOT_TOKEN com o token do BotFather, salve e execute:

```powershell
docker compose --profile telegram up -d telegram
```

Para iniciar os três juntos:

```powershell
docker compose --profile whatsapp --profile telegram up -d
```

Para ver os logs:

```powershell
docker compose logs --tail=100 api
docker compose logs --tail=100 whatsapp
docker compose logs --tail=100 telegram
```

Para parar sem apagar os dados:

```powershell
docker compose --profile whatsapp --profile telegram down
```

Não use down -v: essa opção apaga volumes, incluindo o histórico que bloqueia testes repetidos.

## Alternativa: sem Docker

Requisitos: Python 3.12+ e Node.js 22+.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m app.manage init
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Mantenha esse PowerShell aberto. Abra outro, na mesma pasta, para Telegram:

```powershell
.venv\Scripts\python.exe workers/telegram/bot.py
```

E outro para WhatsApp:

```powershell
cd workers/whatsapp
npm ci
npm start
```

Se o Chromium não iniciar, configure CHROME_BIN no .env com o caminho do Chrome instalado. Exemplo Windows (use barras normais):

```dotenv
CHROME_BIN=C:/Program Files/Google/Chrome/Application/chrome.exe
```

O QR Code aparece no painel. Fechar os terminais interrompe os respectivos serviços. Fechar o navegador do painel não interrompe os bots.

## Autenticador / 2FA

```powershell
docker compose run --rm api python -m app.manage enable-2fa
```

Ou sem Docker:

```powershell
.venv\Scripts\python.exe -m app.manage enable-2fa
```

Cadastre a chave no autenticador e informe o código para confirmar. Guarde a chave em local privado. Depois será necessário senha + código para entrar. O mesmo código não pode ser reutilizado no mesmo intervalo.
