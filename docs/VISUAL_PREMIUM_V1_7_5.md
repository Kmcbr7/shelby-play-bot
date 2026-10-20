# SHELBY PLAY — Identidade Premium V1.7.5

Base: V1.7.4, preservando endpoints, fluxos de Telegram/WhatsApp, dados, Pix, testes, aplicativos e volumes.

## O que mudou
- Menu lateral azul-marinho com opção ativa azul royal elétrico.
- Hero dourado/azul apenas na Visão geral.
- Cartões, tabelas e formulários com contraste renovado.
- Logomarca em PNG com transparência aproximada, sem círculo/avatar.
- Todos os indicadores continuam vinculados aos dados reais da API; os números da imagem de referência eram fictícios.

## O que NÃO mudou
- Banco de dados, migrations, regras de testes e autenticação.
- Dockerfiles específicos, configurações de serviço e integração externa experimental, que permanece desativada por padrão.
- Não há compatibilidade garantida com App Key/Auth Key do BotBot: elas são geradas pelo serviço deles. Não forneça segredos nos prints.

## Atualização segura no EasyPanel
1. Faça backup consistente do volume da API e do WhatsApp e confira possibilidade de restauração.
2. Não remova os serviços nem os volumes existentes. Preserve variáveis de ambiente e segredos.
3. Faça upload deste ZIP no serviço API, mantendo `Dockerfile.api`, implante e teste login, clientes, aplicativos e pedidos.
4. Como a alteração é prioritariamente visual no painel servido pela API, os workers existentes não precisam de nova implantação apenas por esta mudança.
5. Em caso de erro, volte à imagem anterior do serviço e preserve volumes.

## Pendências conhecidas
- Automação de testes do fornecedor ainda depende do contrato/API suportados.
- Visual da prévia é referência: os dados do painel são reais, e a organização funcional existente foi preservada.
- Verificação final precisa ser feita no ambiente EasyPanel da instalação real.
