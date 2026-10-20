# EasyPanel, produção e segurança

Crie um projeto próprio Shelby Play, separado da Shelby Store. Configure três serviços Docker independentes. Não é necessário expor os workers à internet.

## API/painel

Build pelo Dockerfile da raiz, porta interna 8000. Monte armazenamento persistente em /app/data, com permissão de escrita para UID 1000. Configure as variáveis do .env, principalmente WORKER_TOKEN e ENCRYPTION_KEY, e mantenha as mesmas chaves ao atualizar.

Defina ENVIRONMENT=production, COOKIE_SECURE=true e BASE_URL=https://seu-dominio (sem barra final). Configure domínio com HTTPS no proxy do EasyPanel. Restrinja a porta direta da API à rede interna; não exponha 8000 na internet sem o proxy. A API não confia em cabeçalhos de proxy fornecidos por clientes.

Crie o administrador executando python -m app.manage init no console interativo do container. Configure 2FA com python -m app.manage enable-2fa. Sem volume/configuração persistente, o histórico pode ser perdido e o bloqueio de testes deixa de funcionar.

## WhatsApp

Use workers/whatsapp/Dockerfile com contexto na raiz do projeto. Configure WORKER_TOKEN igual ao da API, BACKEND_URL com o endereço interno da API, WORKER_DATA=/app/data, WA_SESSION=shelby-play. Monte volume persistente /app/data, com escrita para UID 1000. Recomendação inicial: 1–2 GB de RAM para Chromium; ajuste conforme uso. Esse valor é uma estimativa operacional, não benchmark.

O Chromium do container inicia com --no-sandbox para compatibilidade com esse ambiente; o processo do worker roda como usuário node. Mantenha o container isolado, sem modo privilegiado, sem montar socket Docker e sem expor dados de sessão. Não há garantia contra bloqueios ou mudanças do WhatsApp numa integração não oficial.

## Telegram

Use Dockerfile da raiz e comando python workers/telegram/bot.py. Configure TELEGRAM_BOT_TOKEN, WORKER_TOKEN e BACKEND_URL internos. Monte /app/telegram-data, com escrita para UID 1000, e WORKER_DATA=/app/telegram-data. Um worker por token, sem múltiplos consumidores simultâneos do long polling.

## Acesso e dados

- Senha scrypt com salt aleatório; sem cadastro público e sem senha padrão.
- Sessão no servidor, cookie HttpOnly/SameSite=Strict, Secure em produção, validade de uma hora.
- CSRF em alterações do painel e verificação de Origin. 2FA TOTP opcional via CLI; ative para produção.
- Bloqueio após cinco tentativas por combinação IP/e-mail, por 15 minutos. Se o proxy concentra o IP, essa combinação compartilha a janela; não substitui limite de tráfego no proxy.
- Tokens dos workers são segredos que dão acesso às APIs internas. Mantenha a rede e as chaves privadas.
- Endpoints de geração, respostas de acesso e segredo TOTP criptografados com Fernet. Banco completo não é criptografado; proteja discos e backups, pois nomes, telefones e comprovantes continuam sendo dados pessoais.
- Sem acesso externo de geração durante validações locais. Sem URLs de geração no frontend ou nas mensagens do cliente.
- Downloads de comprovantes exigem sessão administrativa e são anexos, não HTML executado no navegador.
- Auditoria registra ações sem gravar senhas ou respostas completas.

Use o painel apenas para sua operação autorizada. Não compartilhe o ZIP publicamente: ele inclui links privados de configuração transcritos dos prints.

## Backup e atualização

```powershell
docker compose exec api python -m app.manage backup
```

O comando usa sqlite backup API, adequado mesmo com WAL. Copie o backup, .env e comprovantes para um destino privado fora da máquina. Sessions do WhatsApp ficam em outro volume e também precisam de proteção. Faça backup antes de atualizar.

Para restaurar: pare os três serviços, substitua shelby.db por um backup íntegro, remova WAL/SHM antigos somente com os serviços parados, restaure a mesma ENCRYPTION_KEY e comprovantes. Depois reinicie. Testes ocorridos depois daquele backup não estarão na base restaurada: reconcilie com o fornecedor antes de habilitar testes.

Atualize preservando .env e volumes. Nunca use docker compose down -v para atualizar. Não rode duas réplicas do backend SQLite ou dois workers da mesma sessão nesta versão; para escala horizontal, é necessária migração para PostgreSQL/fila distribuída.

O módulo app/private_seed.py contém links em texto para a configuração inicial. Depois de inicializar, remova esse arquivo do código a publicar e mantenha as configurações somente no banco. O comando init tolera a ausência do módulo para bases já configuradas (ver README).
