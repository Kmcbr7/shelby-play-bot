# Atualização 2.4.0 — Pix automático, lembrete de renovação e backup diário

## Pix automático (Configurações → ⚡ Pix automático)
Escolha um recebedor:
- **Mercado Pago**: só o Access Token de produção (APP_USR-…). Webhook enviado automaticamente em cada cobrança.
- **Asaas**: chave de API + chave Pix cadastrada no Asaas. Webhook opcional (evento Cobranças) com o endereço exibido no painel.
- **Efí**: Client ID, Client Secret, certificado .p12 (sem senha) e chave Pix da Efí. Confirmação por consulta automática.
- **Manual**: fluxo antigo (chave + comprovante). Também é o plano B se o provedor falhar.

No bot: o cliente recebe o resumo, o Pix copia e cola em mensagem separada (fácil de copiar), link com QR Code (BASE_URL https) e botão "Já paguei". O sistema consulta o provedor a cada 30 s; o webhook só acelera, e o pagamento é sempre reconsultado na API antes de liberar. Valor menor vai para conferência. Pedido pago gera alerta no Telegram e mensagem ao cliente; a entrega do acesso continua em Pedidos.

Credenciais ficam criptografadas no banco (ENCRYPTION_KEY) e nunca voltam para a tela.

## Lembrete de renovação
Desligado por padrão. Ao ligar: avisa 3 dias antes, 1 dia antes e no vencimento, das 9h às 20h (Brasília), uma vez por etapa, só para clientes com vencimento cadastrado e sem pedido em aberto. Botão "Renovar agora" leva direto ao Pix.

## Backup diário
Às 03h o banco é copiado e compactado em DATA_DIR/backups (7 últimas cópias). Opcional: envio ao Telegram de alertas (até 45 MB). Botão "Fazer backup agora" e download pelo painel. Guarde também o .env: sem ENCRYPTION_KEY os segredos não podem ser lidos.

## Implantação
Somente o serviço API (Dockerfile.api). Tabela pix_charges e configurações são criadas automaticamente. Validação: 195 testes aprovados.
