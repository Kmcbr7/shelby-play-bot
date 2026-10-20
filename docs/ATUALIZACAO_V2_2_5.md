# Shelby Play Bot 2.2.5 — revisão da sequência

## Evidência e correção
As imagens recebidas mostram o resumo com Entendi, continuar e a cobrança Pix, mas não mostram todas as ações intermediárias. Elas não comprovam sozinhas qual botão originou a cobrança. A revisão do código identificou fragilidades concretas: ações críticas de teclados antigos eram aceitas fora da etapa atual, e a ausência do teste por inelegibilidade não vinha acompanhada de explicação.

Correções:
- Entendi, continuar mostra as ações permitidas, sem criar pedido ou gerar Pix.
- Um novo cadastro elegível continua vendo Testar por 3 horas e Contratar.
- Cliente atual/antigo, renovação ou teste anterior recebem o motivo explícito do bloqueio, sem oferecer novo teste.
- Solicitação anterior em conferência é identificada como tal, preservando a proteção contra duplicação.
- Botões antigos de confirmação/contratação/teste, quando não pertencem às opções atuais, não avançam o fluxo: o bot reapresenta as opções da etapa vigente.
- Voltar a Planos limpa o contexto transitório da escolha anterior, preservando cadastros, pedidos já existentes e histórico.
- Escolher outro período limpa destino de cadastro e confirmação anteriores.
- Cadastro sem destino válido não assume cobrança por padrão.
- O cadastro continua sendo confirmado antes do destino escolhido (teste ou contratação). Não foi adicionada confirmação extra de modalidade antes de gerar.

## O que não foi inferido
Não consultamos o banco da instalação do proprietário e não afirmamos que seu contato já usou teste ou que houve clique em botão antigo. Os motivos exibidos serão calculados a partir do cadastro real no ambiente após atualizar. Contas já usadas não foram desbloqueadas; solicitação em conferência permanece contabilizada.

## Atualizar
Faça backup e envie este ZIP completo somente ao serviço API no EasyPanel, mantenha Dockerfile.api e implante. Preserve ENV, volumes, ENCRYPTION_KEY e todas as chaves. Nenhuma variável nova. Os workers WhatsApp e Telegram não mudaram; o GIF funcional do Telegram e WhatsApp sem animação foram preservados. Na instalação conjunta, mantenha Dockerfile da raiz e atualize o serviço único.

Depois, envie Menu, abra Planos e contratação e use os botões da mensagem nova. Siga plano → período → Entendi, continuar. Para um contato elegível haverá Testar por 3 horas; para um contato bloqueado, a razão aparecerá. Não use os botões das mensagens antigas para testar a nova sequência.

## Escopo preservado
Teste continua fora do menu principal. Os nove links administrativos continuam preservados. O fluxo automático Smart TV continua usando completo com/sem adultos. Celular, TV Box e computador ainda encaminham configuração à equipe. Não foram publicados novos fluxos por dispositivo nem presumida compatibilidade dos nove endpoints. Veja MAPA_FLUXO_V2_2_5.md.

## Verificação
57 testes Python aprovados. Incluem sequências WhatsApp/Telegram: resumo → escolhas → contratar → confirmar cadastro → Pix; nenhuma cobrança antes da confirmação; botões antigos sem desvio; ausência de cobrança ao gerar teste; motivos de bloqueio; telefone verificado; histórico e teste único; animação somente Telegram. Não houve envio real, chamada ao fornecedor, alteração do banco remoto ou implantação no EasyPanel nesta revisão.
