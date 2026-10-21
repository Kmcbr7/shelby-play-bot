# Shelby Play Bot · v2.5.3 — Assistente IA Shelby (IA primeiro, equipe quando precisar)

## O que mudou (resumo simples)

1. **A IA responde primeiro.** Quando o cliente precisa de ajuda — problema no acesso, dúvida sobre planos, preços, Pix, instalação, aplicativo, aparelhos, renovação, uma mensagem que o menu não entende ou até quando ele pede um atendente — quem responde primeiro é o **Assistente IA Shelby**.
2. **A IA usa os dados reais do seu sistema:** planos ativos com preços, aplicativos cadastrados, aparelhos atendidos, dados do Pix (nome e banco), link do grupo de suporte, link da MagicTV, horário da equipe e a situação do próprio cliente (plano, vencimento, pedidos, teste). Além disso, usa o texto que você escrever no novo campo **Base de conhecimento**.
3. **Conversa de verdade.** A IA lembra das últimas mensagens e pode conversar várias vezes seguidas (padrão: até 6 respostas por conversa — você escolhe de 1 a 20).
4. **Chama a equipe só quando precisa:**
   - a IA não sabe ou o assunto exige uma pessoa (ela responde internamente `ENCAMINHAR_HUMANO`);
   - o cliente insiste em falar com um atendente depois que a IA tentou ajudar;
   - acabou o limite de respostas da IA na conversa;
   - assuntos que sempre exigem a equipe: **conferência de pagamento** e **troca de plano**.
5. **Segurança:** a IA nunca inventa preços ou compatibilidade, nunca pede senha e nunca confirma pagamento. Se alguma resposta tentar confirmar pagamento ou pedir senha, o sistema bloqueia e manda para a equipe.
6. **Aviso para você no WhatsApp.** Quando um atendimento vai para a equipe, além do Telegram, o bot envia um aviso para **cada número em Contatos Master** e, se você deixar marcado, para o **próprio número do bot** (aparece no chat "Você"). O aviso traz: número do atendimento, nome e telefone do cliente, canal, motivo, **o que a IA já tentou** e os comandos `#resolver N` e `#assumir N`.
7. **IA durante a espera (opcional).** Com a opção ligada, enquanto o cliente espera a equipe, a IA pode continuar tirando dúvidas (sempre avisando que um atendente já foi chamado). Ela para sozinha quando você responde pelo painel, clica em **Assumir** ou envia **`#assumir N`**. Os menus do bot continuam pausados até você resolver.
8. **Novo comando da equipe:** `#assumir 12` — você assume o atendimento #12 e a IA fica em silêncio nessa conversa.
9. **Provedor de IA à sua escolha, inclusive grátis:** Google Gemini (gratuito), OpenAI ou Groq (gratuito com limites).
10. **Correção no painel:** a aba **Configurações → Suporte e IA** voltou a mostrar os campos da IA, e a aba **Fornecedor** voltou a mostrar seus campos.

Se a IA estiver desligada ou sem chave, tudo funciona como antes: o suporte vai direto para a equipe.

---

## Passo a passo: pegar a chave GRÁTIS do Gemini

1. No computador ou celular, abra: **https://aistudio.google.com/apikey**
2. Entre com sua conta Google (Gmail).
3. Se aparecer uma tela de termos, marque a caixinha e clique em **Continuar/Aceitar**.
4. Clique no botão **Create API key** (Criar chave de API).
5. Se pedir um projeto, escolha o que aparecer (ou **Create API key in new project**).
6. A chave aparece (começa com `AIza...`). Clique em **Copiar**.
7. Guarde essa chave só para você. Não mande em grupo nem mostre em print.

> O plano gratuito do Gemini tem limite de uso por minuto e por dia. Para um bot de atendimento normal, costuma ser suficiente. Se um dia passar do limite, o bot simplesmente encaminha o cliente para a equipe.

## Passo a passo: configurar no painel

1. Abra o painel e entre em **⚙ Configurações**.
2. Clique na aba **Suporte e IA**.
3. No quadro **🤖 Assistente IA Shelby**:
   - **Provedor de IA:** escolha **Google Gemini (gratuito)**.
   - **Chave da IA:** cole a chave que você copiou (`AIza...`).
   - **Modelo:** deixe `gemini-2.5-flash` (ou vazio — usa o padrão).
   - **Limite diário de respostas por cliente:** 20 está bom.
   - **Máximo de respostas da IA por conversa:** 6 está bom.
   - **Base de conhecimento:** escreva suas perguntas frequentes. Exemplo:
     ```
     Instalação na Samsung: abra a loja Samsung Apps, procure o app e instale.
     Renovação: pode renovar antes de vencer, os dias são somados.
     Aceitamos somente Pix.
     ```
     Não precisa escrever preços dos planos: o bot já pega da página **Planos**.
   - **Instruções de comportamento da IA:** já vem pronto, com o jeito de atender da Shelby Play. Pode ajustar se quiser.
   - Marque **Habilitar Assistente IA**.
   - (Opcional) Marque **IA continua ajudando enquanto o cliente espera a equipe**.
   - Deixe marcado **Também avisar no próprio número do bot** se quiser receber o aviso no chat "Você" do WhatsApp do bot.
4. Clique em **Salvar configurações**.
5. Confira em **Segurança → Contatos Master** se o seu WhatsApp pessoal está cadastrado e se **Habilitar acesso Master** está marcado (é assim que você recebe os avisos e usa `#resolver` e `#assumir`).

### Já usava OpenAI?
Nada muda: quem já tinha chave salva continua na **OpenAI** automaticamente. Para trocar para o Gemini grátis, escolha **Google Gemini** no provedor, **cole a chave do Gemini** e salve. (Cada provedor tem a sua chave.)

### Groq (outra opção grátis)
Crie a chave em https://console.groq.com/keys, escolha **Groq** no provedor e cole a chave (começa com `gsk_`). Modelo padrão: `openai/gpt-oss-120b`.

---

## Como testar (2 minutos)
1. De outro celular (não o Master), mande para o bot: **"Quanto custa o plano para 1 TV?"** → a IA responde com o preço cadastrado.
2. Responda **"quero falar com um atendente"** → o atendimento vai para a equipe e você recebe o aviso no WhatsApp com o resumo.
3. No seu WhatsApp pessoal, no chat com o bot, envie **`#assumir N`** e depois **`#resolver N`**.

> Dica: os comandos devem ser enviados **do seu número pessoal para o bot**. Mensagens que o próprio número do bot manda para si mesmo são ignoradas pelo bot (isso evita repetição).
> Se o aviso não chegar no seu WhatsApp, confira se o número em Contatos Master está igual ao que o WhatsApp usa (com DDI 55 e DDD). É o mesmo número que já faz o `#resolver` funcionar.

---

## Implantação (ordem de atualização)

Nesta versão **mudou somente o código da API**.

1. **API `shelby-play`** (Dockerfile `Dockerfile.api`) → clique em **Implantar/Deploy**. Mantenha as variáveis (ENV) e o volume `/app/data`.
2. **WhatsApp `shelby-play-whatsapp`** → **não precisa** reimplantar (o worker não mudou; ele já envia para qualquer número no formato `55...@c.us`).
3. **Telegram** → **não precisa** reimplantar.

Depois do deploy, abra o painel e aperte **Ctrl + F5** (ou feche e abra o navegador) para carregar a tela nova de Configurações.

Testes automáticos: **232 aprovados**.
