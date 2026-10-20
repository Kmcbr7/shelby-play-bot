# Shelby Play Bot 2.2.2 — boas-vindas animadas

## O que foi aprovado e aplicado
Na abertura do atendimento, o bot envia o robô acenando e depois a saudação com o menu existente. Os cinco botões mantêm seus emojis e destinos:

- ✨ Conhecer a Shelby Play
- 💳 Planos e contratação
- 📺 Ativar aplicativo
- 🔄 Renovar acesso
- 🛠 Suporte

Nenhum submenu foi reorganizado. Não foi adicionada confirmação antes de gerar teste. Plano, cadastro, elegibilidade, Pix, instalação, suporte e os nove links do catálogo continuam como antes. A animação é uma mensagem separada e não substitui os botões.

## Momento de exibição
A saudação animada é registrada na abertura por canal e conversa. Voltar ao menu durante o atendimento não envia outra animação. Depois do intervalo de inatividade existente de 10 minutos, a próxima abertura pode receber nova animação. Não há envio automático apenas porque o cliente ficou ausente: ele precisa interagir novamente.

A pausa para atendimento humano continua impedindo automações. Conexões exclusivas de marketing não recebem essa saudação pelo fluxo de atendimento. A mídia é local e fixa, não baixa endereços arbitrários.

Telegram: sendAnimation com arquivo MP4 enviado pelo worker. WhatsApp: envio do MP4 como animação pela API sendVideoAsGif. A animação tem cerca de 2 segundos, 320×320, H.264, sem áudio e cerca de 74 KB. O GIF original aprovado também acompanha o projeto em workers/assets/shelby-welcome.gif.

## Falha e reenvio
A animação é opcional: se o envio for recusado ou o arquivo estiver indisponível, o worker registra o aviso, marca a animação como ignorada (sem inventar entrega) e segue para o menu. O ID da animação e um recibo local persistente evitam repetir a mesma tentativa após reinício/perda de ACK. Um recibo antes do envio privilegia não duplicar a animação; uma interrupção nesse ponto pode fazer com que só o menu seja recebido. Não há promessa de entrega garantida da mídia.

## Atualização da sua instalação separada no EasyPanel
Faça backup de ENV e volumes. Use o mesmo ZIP completo nos três serviços, mantendo as configurações atuais. Atualize os workers antes da API:

1. shelby-play-whatsapp: envie o ZIP, mantenha workers/whatsapp/Dockerfile e implante.
2. shelby-play-telegram: envie o ZIP, mantenha Dockerfile.telegram e implante.
3. shelby-play-api: envie o ZIP, mantenha Dockerfile.api e implante.

Preserve WORKER_TOKEN, ENCRYPTION_KEY, BACKEND_URL, token Telegram, todas as demais variáveis e volumes/sessões. Nenhuma variável nova é necessária. O volume do worker guarda o recibo da mídia; não o limpe durante atualização. Os Dockerfiles incluem os arquivos locais necessários. Na instalação conjunta com Dockerfile da raiz, basta atualizar aquele serviço; não migre uma instalação separada para esse modo durante esta alteração.

## Como testar após implantar
Com seu próprio contato, inicie a conversa no bot. A sequência esperada é animação → saudação → menu. Volte ao menu e confirme que o robô não é repetido. Para uma nova abertura, aguarde pelo menos 10 minutos sem interação e envie outra mensagem. Um telefone pode testar a recepção mesmo que não tenha direito a novo teste de conteúdo; essa saudação não altera a regra de avaliação única.

Não é necessário gerar teste no fornecedor para conferir a animação. A geração real deve continuar sendo validada separadamente, dentro da regra de elegibilidade.

## Verificação
52 testes Python e 12 testes Node aprovados. Incluem: ordem animação/menu, ausência de repetição ao retornar, nova abertura após inatividade, pausa humana, isolamento entre contas, fila e eventos sem duplicação, envio e falha simulados nos workers WhatsApp e Telegram e disponibilidade da mídia. O Telegram usa transporte HTTP simulado com arquivo MP4 real; o WhatsApp usa cliente simulado. Não houve mensagem real, chamada ao fornecedor ou implantação no EasyPanel nesta revisão. A reprodução em suas contas reais continua sendo a verificação final.
