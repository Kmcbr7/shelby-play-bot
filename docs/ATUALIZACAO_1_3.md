# Shelby Play 1.3 — cores da marca, favicon e conexões pelo painel

Este pacote é SHELBY PLAY. Não copiar na pasta do Shelby Store.

## Atualizar sem perder dados

1. Abra PowerShell na sua pasta ATUAL do Shelby Play.
2. Com a API ligada, faça backup: `docker compose exec api python -m app.manage backup`. O backup fica no volume de dados, em /app/data/backups. Guarde também sua .env em local protegido.
3. Pare todos os serviços: `docker compose --profile whatsapp --profile telegram stop`.
4. Extraia este ZIP em outra pasta. Copie o conteúdo de SHELBY_PLAY_PREMIUM para a pasta atual e aceite substituir o código. Preserve a sua .env e os volumes. Não execute setup_env.py ou init novamente. Não copie arquivos do Shelby Store.
5. Execute `docker compose up -d --build`. Agora o comando inicia API, WhatsApp e Telegram sem exigir perfis.
6. Confira `docker compose ps`. Abra http://localhost:8000/login e use Ctrl+F5. Feche e reabra a aba caso o favicon antigo permaneça.

Não use down -v. A identidade do projeto Compose depende da pasta atual; mantenha-a para reutilizar os mesmos volumes e sessões.

## Conectar pelo painel

Abra Conexões após iniciar os serviços:
- WhatsApp: Gerar QR Code, leia no celular em Aparelhos conectados. Atualizar pede uma renovação quando necessária. Desconectar encerra a sessão. O painel atualiza o status automaticamente.
- Telegram: Configurar token, salvar token do BotFather e Conectar bot. Atualizar verifica o estado; Desconectar pausa o canal. Token cifrado no banco, não precisa editar .env para configurar o bot.

O painel comanda os workers em execução. Não pode ligar containers parados. Sem conexão ou token configurado, os serviços ficam aguardando; iniciar os containers não autentica contas automaticamente. Use um token exclusivo, sem outro processo usando polling ou webhook.

## Aparência

Azul royal e violeta visíveis no painel completo e login; dourado nos destaques; QR mantido preto sobre branco para leitura. Logo existente preservada. Favicon S/raio dourado incluído no login e painel. Capas de produtos não fazem parte deste projeto de atendimento.

## Comandos

- Iniciar / atualizar: docker compose up -d --build
- Parar: docker compose stop
- Estado: docker compose ps
- Logs: docker compose logs -f --tail=100
- Logs WhatsApp: docker compose logs -f --tail=100 whatsapp
- Logs Telegram: docker compose logs -f --tail=100 telegram

Pareamento real WhatsApp e autenticação com token real Telegram precisam ser testados no seu PC. Testes locais usam serviços simulados; não há promessa de conexão externa validada.
