# Atualização 1.2 — identidade Shelby Play e central de conexões

## Atualizar no Windows com Docker Desktop

1. Na pasta antiga do projeto, pare os serviços sem apagar os volumes:

```powershell
docker compose --profile whatsapp --profile telegram stop
```

2. Extraia o ZIP atualizado em uma pasta temporária. Copie o conteúdo de `SHELBY_PLAY_PREMIUM` para a pasta existente e substitua os arquivos de código.
3. Preserve o arquivo `.env` atual e os volumes Docker. Não execute novamente `setup_env.py`, não recrie as chaves e não use `down -v`.
4. Confira que `.env.example` também foi copiado, ao lado de `Dockerfile`.
5. Execute um único comando na pasta existente:

```powershell
docker compose --profile whatsapp --profile telegram up -d --build
```

6. Aguarde terminar. Acesse http://localhost:8000/login, pressione Ctrl+F5 e entre com seu e-mail e senha atuais. Não é necessário executar `init` novamente. A migração do banco é automática e preserva clientes, pedidos, histórico de testes e contas administrativas.

## WhatsApp

- **Gerar QR Code:** solicita a conexão ou reconexão. Se já estiver conectado, desconecte primeiro para trocar a conta.
- **Atualizar:** verifica o estado atual. Se não estiver conectado, pede a renovação do QR ao WhatsApp.
- **Desconectar:** solicita logout da conta e fecha o navegador da sessão. O serviço permanece rodando, aguardando uma nova solicitação pelo painel. Se a operação falhar, o painel informa a falha.
- O QR é gerado a partir do código atual de pareamento, com módulos pretos, fundo branco e margem de leitura. Não reutiliza um print.
- O painel acompanha o estado a cada 3 segundos. O horário do QR só muda quando o código efetivamente muda; a comunicação periódica do serviço não prolonga a validade.
- Códigos com mais de 45 segundos são ocultados como precaução. Essa janela não é uma garantia de validade: o próprio WhatsApp pode invalidar o código antes. Clique em Atualizar se necessário.
- Leia em WhatsApp → Aparelhos conectados → Conectar aparelho. Após a conexão, o código desaparece e aparece a conta vinculada.

## Telegram

1. Crie um bot exclusivo em @BotFather.
2. Clique em **Configurar token**, cole o token e salve. Ele é cifrado no banco e nunca retornado ao painel.
3. Clique em **Conectar bot**. O painel exibe o usuário do bot e o link Abrir bot após a autenticação.
4. **Atualizar** solicita nova verificação do token e do estado do bot.
5. **Desconectar** pausa o recebimento e a entrega de mensagens desse canal. Preserva o token, o histórico e as mensagens pendentes para a reconexão; não revoga o token no Telegram.

O `TELEGRAM_BOT_TOKEN` do `.env` continua funcionando como alternativa. O token salvo no painel tem prioridade. Sem token, o serviço fica aguardando configuração, em vez de encerrar repetidamente.

Um bot com webhook em outro serviço recebe aviso de conflito. A atualização não remove esse webhook automaticamente; use um bot exclusivo ou desligue a integração anterior. Não execute dois processos de polling com o mesmo token.

## Estados e ações

O painel distingue conectado, aguardando leitura, código expirado, conectando, desconectado, configuração pendente, erro e serviço indisponível. Mostra a última comunicação e o resultado da última solicitação. Impede ações simultâneas e expira solicitações não concluídas após 120 segundos.

Os botões operam sobre os serviços já iniciados. Eles não iniciam containers parados. Use o comando Docker acima primeiro. A desconexão escolhida no painel é persistida e respeitada após reiniciar os serviços.

## Verificação local

Testes de API, autenticação, proteção do token, fila de ações, expiração de QR, migração, fluxo Telegram com respostas simuladas, e worker WhatsApp com cliente simulado. Interface verificada em computador e celular. Não houve pareamento real com WhatsApp nem conexão com token real do Telegram neste ambiente. Nenhuma URL de geração de teste do fornecedor foi chamada.
