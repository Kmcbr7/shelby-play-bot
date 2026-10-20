# EasyPanel — atualização sem apagar serviços

Este ZIP é a V1.7 com **Dockerfile.telegram** adicionado. O código de negócio foi mantido inalterado.

- API existente: arquivo Dockerfile.api, volume /app/data
- Telegram existente: arquivo Dockerfile.telegram, volume /app/telegram-data, réplicas 1
- WhatsApp existente: arquivo workers/whatsapp/Dockerfile, volume /app/data

No EasyPanel, envie este ZIP como código-fonte de cada serviço, mas configure cada serviço com seu Dockerfile próprio ANTES de implantar.

Telegram: em **Fonte > Construção > Arquivo**, digite Dockerfile.telegram e salve. Em **Avançado > Comando**, mantenha `python workers/telegram/bot.py` ou deixe vazio para usar o CMD da imagem. Não use o Dockerfile padrão com scripts/start_all.py.

API: mantenha Dockerfile.api, já implantado. Não é necessário reimplantar a API para aplicar a correção do Telegram.

WhatsApp: use workers/whatsapp/Dockerfile e preserve a sessão e as variáveis existentes. Antes de implantar, confirmar no EasyPanel a configuração de ambiente e a montagem, pois o Dockerfile do WhatsApp permanece o original.

Verifique BACKEND_URL do Telegram: ela deve alcançar a API pela rede do EasyPanel. O exemplo `http://api:8000` do Docker Compose não deve ser copiado cegamente para o EasyPanel. Preserve WORKER_TOKEN igual ao da API. Não cole segredos no chat.

Backups locais já foram concluídos conforme o usuário; recomenda-se uma cópia externa e testes após cada serviço. Esta modificação foi validada estaticamente, não em execução real no EasyPanel.
