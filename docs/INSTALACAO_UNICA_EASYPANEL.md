# Instalação e atualização no EasyPanel — 1.5

## O que muda

O Dockerfile da raiz agora inicia API, WhatsApp e Telegram. Não cadastre comandos de workers no Avançado do serviço único. Somente a porta 8000 recebe acesso público. Os workers usam localhost internamente. Não precisam de domínio próprio.

## Instalação nova com template

1. No projeto, abra a opção de criar serviço por template JSON (o nome varia conforme a versão do EasyPanel).
2. Copie o conteúdo de `easypanel-template.json`, altere email, senha inicial e nome do serviço se desejar, e crie. Nunca importe com placeholders de senha em produção.
3. No serviço criado, envie **o ZIP de código deste pacote**, em Fonte → Upload. Se o upload exigir tar.gz, use o arquivo tar.gz de código incluído em `deploy/`. Arquivos têm Dockerfile na raiz, sem pasta intermediária.
4. Selecione o builder Dockerfile com caminho `Dockerfile`.
5. Confira Avançado: comando vazio, uma réplica, zero downtime desligado e Tini Init desligado (a imagem já inclui tini).
6. Confira domínio com destino porta 8000. `BASE_URL` deve ser a origem HTTPS exata, sem `/login`. O template usa `https://$(PRIMARY_DOMAIN)`; se sua versão não expandir a variável, substitua pela URL real.
7. Implante. Os três componentes iniciam juntos, e o primeiro administrador é criado com a senha configurada.
8. No painel Shelby Play, configure as contas, Pix, apps e links de teste.

O template prepara ambiente, volume e domínio do serviço. Não contém uma imagem publicada nem o seu código; o upload e escolha do builder são necessários uma vez. Foi validado como JSON, mas não importado no seu EasyPanel.

## Sem suporte ao template JSON

Crie um único App, envie o ZIP de código e selecione Dockerfile da raiz.

Em Ambiente cole e preencha:

```dotenv
ENVIRONMENT=production
COOKIE_SECURE=true
BASE_URL=https://SEU-DOMINIO-REAL
DATA_DIR=/app/data
ADMIN_EMAIL=SEU-EMAIL
ADMIN_PASSWORD=SUA-SENHA-COM-12-OU-MAIS-CARACTERES
WA_SESSION=shelby-play
WA_HEADLESS=true
```

Em instalação nova, o modo único gera as chaves no volume. Em atualização, acrescente obrigatoriamente as chaves originais:

```dotenv
WORKER_TOKEN=CHAVE-ORIGINAL
ENCRYPTION_KEY=CHAVE-ORIGINAL
```

Armazenamento: volume `shelby-play-data` → `/app/data`. Avançado: comando vazio, réplica 1, zero downtime OFF, Tini Init OFF. Domínio: destino 8000. Criar arquivo .env é dispensável em serviço App: usamos as variáveis do processo. Implante.

## Atualizar sua instalação atual com três serviços

1. Faça backup pelo console da API: `python -m app.manage backup`. Guarde backup, chaves originais e comprovantes.
2. Pare os serviços antigos WhatsApp e Telegram antes de iniciar os workers no serviço único. Preserve os volumes antigos; não os exclua.
3. Reaproveite o serviço API existente e **o mesmo volume da API em /app/data**. Envie o novo ZIP de código, mude builder para Dockerfile da raiz, deixe comando vazio, réplica 1 e zero downtime OFF.
4. Preserve WORKER_TOKEN, ENCRYPTION_KEY e BASE_URL originais. Administrador e cadastros existentes permanecem no mesmo banco; não precisa criar outro administrador.
5. Implante. Dentro do volume da API, o modo único cria os diretórios `whatsapp/` e `telegram/`.
6. O token Telegram cadastrado no banco é preservado. O QR antigo estava em outro volume: gere e leia um novo QR no modo único, ou use a migração de diretório abaixo. Não ligue o worker antigo de novo junto com o novo.

Para preservar sessões e offset, copie o conteúdo do antigo volume WhatsApp para `/app/data/whatsapp/` e do antigo Telegram para `/app/data/telegram/`, com todos os workers parados, usando a ferramenta de arquivos/volumes do seu servidor. Preserve permissões UID 1000. A localização física depende do seu EasyPanel; não há comando com caminhos de servidor presumidos neste pacote. Após copiar, implante/inicie o serviço único. Manter o volume do banco é essencial para preservar clientes, pedidos e bloqueio de testes.

## Alternativa: continuar com serviços separados

Para apenas atualizar o fluxo, mantenha os três serviços separados, usando `Dockerfile.api` no serviço API e no Telegram, os comandos anteriores e seus volumes originais. O WhatsApp continua com `workers/whatsapp/Dockerfile`. Esse modo requer mesmas chaves nos workers e API. O arquivo `docker-compose.separado.yml` oferece alternativa em contêineres separados com um comando, exigindo `.env` preenchido.

## Diagnóstico

Logs do serviço único contêm os três processos. Em Conexões, cada canal conserva seu status independente. Faça o teste WhatsApp por outro número; mensagens da própria conta, grupos e status são ignoradas. Abra o Telegram com sua conta e envie `/start`. `/me` retorna o ID para receber alertas.

Se login informa origem inválida, confira BASE_URL. Se há senha incorreta, confira o administrador existente; mudar ADMIN_PASSWORD não altera senha já cadastrada. Se as chaves diferem das do volume, restaure os valores originais. Não apague o banco.

Referências oficiais: https://easypanel.io/docs/services/app e https://easypanel.io/docs/services/compose .
