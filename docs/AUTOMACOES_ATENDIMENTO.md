# Automação segura do atendimento

## O que já existe

O Shelby mantém um chamado por conversa, registra mensagens recebidas, respostas da equipe e respostas da IA, permite assumir o atendimento, pausar ou retomar o bot, resolver com aviso ao cliente e preservar o histórico. A IA possui limite diário, limite de rodadas, horário de atendimento, conhecimento configurável e regras para encaminhar assuntos sensíveis à equipe.

## Automações recomendadas

### Prioridade alta

1. **SLA de primeira resposta** — alertar o administrador quando um chamado aberto ficar sem resposta por 15 minutos e escalar novamente após 1 hora. O alerta deve usar uma chave idempotente por chamado e janela de tempo.
2. **Falha de entrega** — reprocessar mensagens transitórias com backoff, limite de tentativas e alerta quando a mensagem atingir o limite. Nunca duplicar uma resposta humana já confirmada.
3. **Resumo operacional diário** — enviar ao contato Master a quantidade de chamados abertos, Pix em conferência, pagamentos confirmados, vencimentos próximos e falhas de entrega.

### Prioridade média

4. **Follow-up após resolução** — depois de 24 horas, perguntar se o problema foi resolvido. Se o cliente responder, reabrir ou criar um novo chamado vinculado ao anterior.
5. **Vencimento e renovação** — avisar em 7, 3 e 1 dia antes do vencimento e novamente no vencimento. O aviso deve conter somente o caminho seguro para renovação; não deve liberar acesso por resposta do cliente.
6. **Classificação de atendimento** — sugerir categoria, prioridade e resumo para a equipe, mas exigir confirmação humana antes de alterar o chamado.

### Prioridade baixa

7. **Respostas prontas por categoria** — sugestões para instalação, acesso, renovação, pagamento e conexão, sempre editáveis antes do envio.
8. **Pesquisa de satisfação** — registrar uma nota opcional após o encerramento, sem enviar campanhas para quem não autorizou marketing.

## Guardrails

- IA nunca confirma recebimento de Pix, libera acesso, altera plano ou pede senha.
- Cada automação deve possuir uma chave idempotente e uma auditoria.
- Pausar o atendimento deve suspender também automações de envio naquele canal.
- Opt-out de marketing é respeitado por canal.
- A equipe pode assumir o atendimento e silenciar a IA.
- O administrador deve conseguir visualizar, cancelar ou reprocessar uma automação pendente.
