# Shelby Play Bot · v2.5.4 — Horário da equipe, recado fora do horário, Área do Cliente no chat e novos comandos

## O que mudou (resumo simples)

### 1. Correções que apareceram no uso real
- **Canais do WhatsApp não abrem mais atendimento.** Mensagens de *Canais* (o endereço termina em `@newsletter`), listas de transmissão, status e grupos agora são ignoradas pelo worker do WhatsApp e também pela API.
- **Chega de "texto gigante" no aviso.** Quando o cliente manda foto, áudio, vídeo ou arquivo, o bot não trata mais o conteúdo da mídia como texto. No lugar aparece `[imagem]`, `[áudio]`, `[vídeo]` ou `[arquivo]` (com a legenda, se houver).
- **Aviso da equipe mais bonito e curto:**
  ```
  🔔 Shelby Play · Atendimento humano #7
  👤 Cliente: Maria Souza · +55 (62) 99999-8888
  📡 Canal: WhatsApp
  📌 Motivo: Suporte após IA
  📝 Resumo: O cliente pediu ajuda com "o app fecha sozinho". A IA respondeu 2 vez(es); última orientação: ...
  ✅ #resolver 7 · encerra e avisa o cliente
  🙋 #assumir 7 · silencia a IA e você assume
  ```

### 2. Horário da equipe humana (você escolhe)
Padrão: **Domingo fechado · Segunda a sexta 09h às 18h · Sábado 09h às 15h** (horário de Brasília).
Tudo usa esse horário: o menu de Suporte, a IA, o encaminhamento e o recado.
- Dentro do horário: *"🟢 Nossa equipe humana atende agora (hoje até as 18h)."*
- Fora do horário: *"🌙 Nossa equipe humana está offline no momento. Retornamos segunda-feira às 09h."*

### 3. Fora do horário: o cliente deixa um recado
Quando um atendimento vai para a equipe fora do horário:
1. O bot avisa que a equipe está **offline**, diz **quando volta** e pede: **"Deixe seu recado"** (texto, foto ou áudio).
2. Quando o cliente escreve, o bot confirma: *"📝 Recado registrado! Seu atendimento é o #12. Nosso especialista retorna amanhã (quinta-feira) às 09h..."*
3. Você recebe o aviso marcado **🌙 Fora do horário**, já com o recado.
4. Se o cliente mandar mais mensagens, elas entram no mesmo recado. Para não lotar seu WhatsApp, chega **no máximo 1 aviso extra por hora** por atendimento.
5. Se o cliente não deixar recado, você recebe o aviso mesmo assim depois de **10 minutos**.

### 4. Pedido de atendente com educação (e sem encaminhar à toa)
Quando o cliente toca em **👤 Falar com atendente** ou escreve "quero atendente/humano":
- O Shelby cumprimenta pelo nome, se apresenta como **assistente virtual**, diz que vai se dedicar pessoalmente e que, se não conseguir, **chama um especialista**. Depois pede os detalhes do problema.
- Se o cliente só repetir "quero atendente" sem explicar, o bot continua educado e pede os detalhes — **não encaminha ainda**.
- A insistência só é atendida depois que o cliente descreve o problema e a IA tenta de verdade (**padrão: 2 tentativas**, você pode mudar).
- Continua indo **direto** para a equipe quando a IA percebe que precisa de uma pessoa (conferir pagamento, trocar plano, mexer na conta, app pago, fornecedor) ou quando acaba o limite de respostas da IA.

### 5. A IA responde dúvidas gerais também
Planos e preços, como funciona o teste, aparelhos e apps, Pix, renovação, validade, Área do Cliente e horário — sempre com os dados reais do painel. Qualquer texto que o menu não entende vai primeiro para a IA (saudações como "oi" continuam abrindo o menu). Junto com a resposta, a IA sugere botões úteis (ex.: **💳 Ver planos**, **🎁 Experimentar**, **👤 Área do Cliente**).

### 6. Menu principal novo
Saiu o botão "✨ Conhecer a Shelby Play" (agora uma frase de apresentação aparece na boas-vindas). Nova ordem:
1. 🎁 Experimentar
2. 💳 Planos e contratação
3. 👤 Área do Cliente
4. 🔄 Renovar acesso
5. 📲 Apps premium (antes "Ativar aplicativo")
6. 🛠 Suporte

### 7. Área do Cliente dentro do WhatsApp/Telegram
Sem site e sem senha: o cliente é reconhecido pelo próprio número do WhatsApp (ou ID do Telegram).
- 📅 Meu plano e validade (com dias restantes)
- 🔑 Reenviar meus acessos (os dados salvos na entrega do pedido)
- 🔄 Renovar
- 🧾 Meus pagamentos (últimos 5 pedidos)
- 🛠 Suporte · ↩️ Menu

Quem ainda não é cliente vê "Você ainda não tem plano ativo" com os botões Experimentar e Planos. O portal web da Área do Cliente continua **desligado**.

### 8. Teste grátis só com apps gratuitos
Na lista "Já tenho aplicativo / Preciso instalar" do teste aparecem só aplicativos **gratuitos**. Os pagos ficam em **📲 Apps premium**, e o fluxo de teste não mostra mais preço de licença.

---

## Como configurar o horário (passo a passo)
1. Abra o painel → **⚙ Configurações** → aba **Suporte e IA**.
2. No quadro **🤖 Assistente IA Shelby**, desça até **🕘 Horário de atendimento humano**.
3. Para cada dia: marque a caixinha se a equipe atende e escolha **Abre** e **Fecha**. Desmarque os dias de folga.
4. (Opcional) Em **Tentativas mínimas da IA**, deixe **2** (ou escolha de 1 a 10).
5. Clique em **Salvar configurações**.

> Se o fechamento for antes da abertura, o painel avisa o erro e não salva.

---

## Novos comandos da equipe (no seu chat Master com o bot)
Telefone pode ir com ou sem 55, com ou sem traços: `62999998888`, `5562999998888` ou `+55 (62) 99999-8888`.

| Comando | O que faz |
|---|---|
| `#cliente 62999998888` | Ficha: nome, telefone, plano, validade, últimos pagamentos, atendimentos abertos e se está bloqueado |
| `#buscar Maria` | Procura clientes pelo nome (até 10) |
| `#vencendo` | Planos que vencem nos próximos 3 dias |
| `#vencidos` | Planos que venceram nos últimos 30 dias |
| `#bloquear 62999998888` | O bot manda **um** aviso educado e passa a ignorar esse contato |
| `#desbloquear 62999998888` | Libera o contato de novo |
| `#msg 62999998888 Olá!` | Envia uma mensagem ao cliente pelo canal certo (fica na Auditoria) |
| `#pedidos` | Pedidos aguardando Pix ou conferência |
| `#aprovar 15` | Confirma o pagamento do pedido #15 (igual ao botão de confirmar recebimento do Pix no painel) e avisa o cliente |
| `#recusar 15` | Cancela o pedido #15 e avisa o cliente |
| `#resumo` | Vendas de hoje e do mês, clientes ativos, testes de hoje, atendimentos e pedidos pendentes |

Continuam valendo: `#abertos`, `#resolver N`, `#resolver N sem aviso`, `#assumir N`, `#retomar N`, `#comandos`.

> `#aprovar` faz o mesmo que confirmar o recebimento do Pix em **Pedidos** no painel. A entrega do acesso (usuário/senha e validade) continua em **Pedidos → Entregar acesso**, no painel.

---

## Implantação (deploy)

Nesta versão mudaram a **API** e o **worker do WhatsApp**.

1. **API `shelby-play`** (Dockerfile `Dockerfile.api`) → clique em **Implantar/Deploy**. Mantenha as variáveis (ENV) e o volume `/app/data`.
2. **WhatsApp `shelby-play-whatsapp`** → fonte **GitHub**, Dockerfile `workers/whatsapp/Dockerfile`, caminho `/` → clique em **Implantar/Deploy**. Mantenha o volume `/app/data` (é ele que guarda a sessão; assim você **não** precisa ler o QR Code de novo).
3. **Telegram** → **não precisa** reimplantar (o código dele não mudou).

Depois do deploy:
- Abra o painel e aperte **Ctrl + F5** para carregar a tela nova de Configurações.
- Confira se `/health` mostra `"version": "2.5.4"`.

## Como testar (3 minutos)
1. De outro celular, mande **"quero falar com um atendente"** → o Shelby se apresenta e pede detalhes.
2. Mande **"quanto custa o plano mensal"** → a IA responde com o preço cadastrado e sugere **💳 Ver planos**.
3. Toque em **👤 Área do Cliente** → veja plano, validade e pagamentos.
4. No seu WhatsApp Master, envie **`#resumo`** e **`#comandos`**.
5. Fora do horário, peça atendimento → o bot pede o recado e você recebe o aviso **🌙 Fora do horário**.

Testes automáticos: **258 aprovados** (+ 13 testes do worker do WhatsApp).
