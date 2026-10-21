# Shelby Play Bot · v2.5.2 — Comando #resolver e mensagem de encerramento

## O que mudou
- **Comandos secretos da equipe** no chat Master com o bot (o cliente nunca vê):
  - `#abertos` — lista os atendimentos abertos com o número de cada um.
  - `#resolver 12` — encerra o atendimento #12, envia a mensagem profissional de encerramento ao cliente e devolve a conversa ao bot.
  - `#resolver 12 sem aviso` — encerra sem mandar mensagem ao cliente.
  - `#retomar 12` — devolve a conversa ao bot sem encerrar o chamado.
  - `#comandos` — mostra a ajuda.
- Só contatos Master verificados (número do WhatsApp entregue pelo worker ou ID pessoal do Telegram) podem usar. Se um cliente digitar `#resolver`, nada acontece.
- **Mensagem de encerramento profissional** enviada ao cliente ao resolver (pelo comando ou pelo botão do painel). Personalizável em Configurações → Encerramento de atendimento, com `{nome}` e `{atendimento}`.
- Botão do painel agora se chama **✅ Resolver e avisar cliente**. No celular, ao tocar no atendimento a tela rola até a conversa e os botões ficam fixos no topo.
- O alerta de atendimento humano agora mostra o comando pronto: `#resolver N`.

## Como usar
1. Painel → Segurança → **Contatos Master**: marque "Habilitar acesso Master" e cadastre seu WhatsApp pessoal com DDI e DDD (ex.: 5562999999999). Salve.
2. Do seu WhatsApp pessoal, abra a conversa com o número do bot e envie `#abertos`.
3. Para encerrar, envie `#resolver 4` (troque 4 pelo número do atendimento).

> Importante: o comando deve ser enviado do seu número pessoal para o bot. Se você digitar dentro da conversa do cliente usando o próprio WhatsApp do bot, a mensagem vai para o cliente.

## Implantação
Atualize somente o serviço da **API** (`Dockerfile.api`). WhatsApp e Telegram não precisam ser reimplantados para esta versão.

Testes: 215 aprovados.
