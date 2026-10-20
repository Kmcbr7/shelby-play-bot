# Shelby Play Bot 2.2.3

## Recepção ajustada
Primeira linha: 👋 Bom dia/Boa tarde/Boa noite, [nome]!
Segunda linha: 🤖 Sou o Shelby, assistente virtual da Shelby Play.
Linha em branco, seguida de: Como posso ajudar?

O nome de exibição é normalizado para não inserir quebras na saudação. As opções, emojis e destinos do menu permanecem iguais. O login aprovado, nove cartões de links, dados e credenciais continuam preservados.

## Animação não apareceu no Telegram
O print mostra que o texto chegou; não comprova por que a mídia não foi enviada. Esta atualização não afirma que a causa já foi confirmada. A animação é emitida pela API, enviada pelo worker Telegram e exige que esse worker também esteja atualizado com os arquivos de mídia.

Os logs agora distinguem:
- arquivo ausente: atualizar o serviço Telegram com Dockerfile.telegram e workers/assets;
- recusa do Telegram: registra apenas HTTP, sem token nem corpo sensível;
- falha de rede/timeout;
- tentativa anterior sem entrega confirmada;
- envio confirmado pelo Telegram.

Não publicamos o token nem a URL autenticada nos logs. A recepção textual segue se a animação falhar. O envio continua opcional e não é repetido ao voltar ao menu durante a mesma sessão.

## Atualizar e conferir
Faça backup e preserve ENV/ENCRYPTION_KEY/volumes. Não há variável nova.
1. Envie o ZIP completo ao serviço shelby-play-telegram, mantenha Dockerfile.telegram e implante.
2. Envie o mesmo ZIP à API, mantenha Dockerfile.api e implante.
3. Se o WhatsApp ainda não recebeu a versão animada anterior, atualize-o também, com workers/whatsapp/Dockerfile.

Na instalação conjunta, mantenha o Dockerfile da raiz e atualize o serviço único.

Aguarde 10 minutos sem interação com o bot e envie Oi para criar nova abertura. Mensagens durante esse intervalo renovam o tempo de inatividade. Os testes não devem ser feitos apenas clicando repetidamente em Menu principal: isso preserva a regra de não repetir o robô.

No EasyPanel, abra os logs do serviço Telegram durante a nova abertura. Se a animação não aparecer, compartilhe somente a linha iniciada por Saudação animada e qualquer status HTTP, sem tokens/credenciais. A causa real e a reprodução na conta precisam dessa evidência.

Se necessário conferir o arquivo pelo console do serviço Telegram, este comando não imprime segredos:
python -c "from pathlib import Path; p=Path('/app/workers/assets/shelby-welcome.mp4'); print('Arquivo presente:', p.exists()); print('Bytes:', p.stat().st_size if p.exists() else 0)"

## Validação
52 testes Python aprovados, incluindo conteúdo exato das linhas e envio/falha da animação por transporte HTTP simulado. Não houve acesso ao EasyPanel, envio real, chamada ao fornecedor ou confirmação da causa no ambiente do proprietário nesta revisão.
