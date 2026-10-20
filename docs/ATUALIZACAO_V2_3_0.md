# Atualização 2.3.0 — Marketing Pro com escudo anti-spam

- Novo ícone de megafone no menu e tela de Marketing redesenhada (Central de Campanhas, Escudo anti-spam e saúde por conexão).
- Score de entrega no editor: avalia links, encurtadores, maiúsculas, emojis, termos de risco e personalização, com dicas.
- Personalização e variações: {nome}, {primeiro_nome} e spintax {Oi|Olá|E aí}; cada envio sai com texto diferente. Prévia de como a mensagem chega.
- Proteção inteligente ao agendar (ligadas por padrão no painel):
  - Ritmo humanizado: intervalo varia de 100% a 160% do configurado.
  - Aquecimento de número: 20 envios no primeiro dia de Marketing da conexão, +15 por dia, respeitando o limite diário.
  - Pausa por descadastros: pausa a campanha se 5% (mínimo 3) dos destinatários enviados pedirem SAIR.
- Novos padrões sugeridos: intervalo 90 s, 80 por dia, das 9h às 20h.
- Endpoints: POST /api/ui/marketing/score e GET /api/ui/marketing/health.
- Banco: colunas novas criadas automaticamente (campaign_runs.humanize/warmup/optout_guard e service_accounts.marketing_since).

Implantação: altera somente a API e o painel. Atualize o serviço API no EasyPanel (Dockerfile.api), mantendo volumes, e implante. Telegram e WhatsApp não precisam de nova implantação.

Validação local: 187 testes Python aprovados e navegação real em desktop e celular.
