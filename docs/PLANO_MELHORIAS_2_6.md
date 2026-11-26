# Plano de melhorias Shelby Systems

## Objetivo

Evoluir o painel e a operação do Shelby Systems sem quebrar os fluxos existentes de WhatsApp, Telegram, testes, pedidos, atendimento e marketing.

## Fase 1 — Operação e experiência

- Dashboard com bloco “Atenção agora” para Pix em conferência, atendimentos abertos, vencimentos próximos, conexões offline e falhas de entrega.
- Busca global com acesso direto às fichas de cliente, pedido e teste.
- Ficha 360º do cliente com dados, pedidos, testes, tickets, mensagens e ações rápidas.
- Renovação rápida a partir da ficha do cliente e das listas.
- Estados de carregamento, vazio, erro e confirmação mais claros.
- Melhorias de responsividade para tabelas e ações no celular.
- Consolidação gradual dos componentes visuais e dos ícones.

## Fase 2 — Vendas e pagamentos

- Fluxo de renovação com plano, período, resumo e cobrança.
- Pix com QR Code e copia e cola por provedor autorizado.
- Webhook idempotente, confirmação automática e liberação após pagamento confirmado.
- Mensagens automáticas de cobrança, confirmação e vencimento.

## Fase 3 — Atendimento e CRM

- Fila por prioridade, etiquetas, responsável e tempo sem resposta.
- Respostas prontas e histórico unificado por cliente.
- Funil de vendas: contato, interessado, teste, pagamento, ativo, vencendo e ex-cliente.
- Permissões por função: proprietário, administrador, financeiro, atendente, marketing e leitura.

## Fase 4 — Gestão e confiabilidade

- Relatórios por período, plano, canal, conversão, renovação e ticket médio.
- Exportação CSV/Excel.
- Centro de saúde com API, workers, filas, conexões, banco e backup.
- Backup automático verificável e restauração documentada.
- Paginação server-side, logs estruturados e alertas operacionais.
- Suíte de testes para permissões, pagamentos, webhooks e automações.

## Regras de segurança

Nenhum pagamento deve liberar acesso somente por informação enviada pelo cliente. Segredos e credenciais ficam criptografados ou em secrets do ambiente. Toda alteração administrativa deve gerar auditoria. Webhooks devem ser autenticados e idempotentes. Dados de acesso nunca aparecem em listagens ou exportações comuns.
