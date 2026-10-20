# Shelby Play Bot 2.2.4

## Pedido aplicado
WhatsApp volta ao atendimento por texto e menu, sem saudação animada. A API não enfileira novas animações para WhatsApp, e o worker ignora/encerra como ignoradas as saudações animadas pendentes de versões anteriores. ListMenu, alternativas numeradas, mensagens em linhas separadas, emojis e demais etapas permanecem. O Dockerfile do WhatsApp não precisa mais copiar os arquivos da animação.

Telegram mantém o GIF/MP4 aprovado, saudação em linhas separadas e botões. O código do worker Telegram e seus arquivos de mídia não foram alterados nesta versão. Mantém a regra de uma animação por abertura, sem repetição ao voltar ao menu durante o atendimento.

## Encontrar a geração automática de teste
O teste não fica no menu principal, conforme o fluxo aprovado. Caminho:

1. Planos e contratação.
2. Escolher Start, Premium ou Family; para Premium/Family, escolher quantidade de dispositivos.
3. Escolher um período com preço disponível, como 30 dias.
4. Conferir o resumo e tocar em Entendi, continuar.
5. Um novo contato elegível verá Testar por 3 horas junto de Contratar.
6. Selecionar Smart TV, marca e aplicativo.
7. Continuar com o teste e escolher Completo com adultos ou Completo sem adultos.
8. Informar/confirmar os dados de cadastro solicitados; o fluxo chama internamente o link correspondente e devolve os dados reconhecidos do fornecedor.

Não foi adicionada confirmação extra de modalidade antes de gerar. A confirmação de dados de cadastro já existia e permanece.

## Se o botão não aparecer
- Clientes atuais, antigos e quem já solicitou teste não podem receber outro. Trocar canal ou reiniciar conversa não apaga o histórico.
- Uma solicitação em conferência também permanece no histórico, pois o fornecedor pode já ter criado o acesso.
- Renovação de cliente não oferece teste.
- Sem período com plano ativo e preço válido, o fluxo encaminha para cotação e não alcança a oferta de teste.
- Telegram precisa de telefone verificado para a geração; o bot solicita o próprio contato quando necessário.

Não apagamos o histórico nem liberamos um segundo teste para facilitar a verificação. É possível conferir as telas com um contato realmente novo, dentro da regra aprovada.

## Configuração necessária
Em Configurações → Testes, verifique Habilitar geração automática. Em Testes, confira o link da modalidade escolhida e, em Configurações → Fornecedor, método e reconhecimento da resposta.

Salvar links não habilita automaticamente a geração. O status Configurado informa apenas que há um link salvo. Os nove cartões administrativos continuam cadastrados; o fluxo de Smart TV usa adult e o link anterior family. Completo sem adultos está na seção recolhida Configuração anterior preservada. Não associe outro endpoint a family para simular essa modalidade.

Celular, TV Box e computador continuam encaminhando a configuração à equipe no fluxo existente. As modalidades adicionais não foram publicadas automaticamente nos menus sem definir sua segmentação com o proprietário.

## Atualizar no EasyPanel
Faça backup. Envie o mesmo ZIP completo ao WhatsApp e à API, mantendo workers/whatsapp/Dockerfile e Dockerfile.api, respectivamente, e implante. Preserve ENV, tokens, ENCRYPTION_KEY, sessões e volumes. Nenhuma variável nova é necessária.

O serviço Telegram que já funciona não precisa de nova implantação por esta mudança; o ZIP contém o mesmo worker e mídia. Se desejar manter o código-fonte dos três serviços na mesma versão, pode enviar o mesmo ZIP ao Telegram mantendo Dockerfile.telegram. Na instalação conjunta com Dockerfile da raiz, atualize o serviço único.

## Verificação
53 testes Python e 11 testes Node aprovados: WhatsApp sem animação mesmo após inatividade, descarte das mídias antigas, Telegram com animação e funcionamento da fila, saudação em linhas separadas, fluxo completo de teste Smart TV e bloqueio de repetição entre canais. O Telegram funcional real foi relatado pelo proprietário; a ausência de animação no WhatsApp foi tratada conforme a solicitação de retirada, não como envio corrigido. Não houve envio real, chamada ao fornecedor ou acesso ao EasyPanel nesta revisão.
