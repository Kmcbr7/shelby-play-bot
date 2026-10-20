# Shelby Play Bot 2.2.0

## Atualizar
Faça backup do banco/volume e ENV no EasyPanel. Envie este projeto completo, implante usando o Dockerfile da raiz e preserve volumes, ENV e ENCRYPTION_KEY. Após implantar, atualize a página com Ctrl+F5. Não é necessário adicionar variáveis de ambiente. As chaves próprias que você cadastrou no revendedor não são substituídas na atualização.

## Sete modalidades de configuração
Em Testes → Links internos de geração há um cartão para cada modalidade:

| Modalidade | Origem | Identificador preservado ou novo |
|---|---|---|
| Completo com adultos | IPTV POWER · TESTE COMPLETO C/ ADULTO | adult |
| Completo sem adultos | IPTV POWER · TESTE COMPLETO S/ ADULTO | family |
| 2 telas + PixelP2 · 2 telas | IPTV POWER · 2 TELAS + PIXELP2 - 2 TELAS | dual |
| Aplicativo parceiro | IPTV POWER · TESTE APLICATIVO PARCEIRO | partners |
| P2Power | P2POWER | p2power |
| PixelP2 · 3 horas | PIXELP2 · 3 H TESTE | pixelp2 |
| Power Music · 12 horas | POWER MUSIC · TESTE 12 HRS | music |

Cole o respectivo link HTTPS do seu painel fornecedor no cartão e use Salvar link. Também é possível preencher vários e Salvar todos os links preenchidos. Campos vazios preservam os valores anteriores. Configurado significa que existe um link salvo; não é resultado de teste externo ou garantia de funcionamento.

Carregar salvo consulta o link sob autenticação administrativa e proteção CSRF. Ele inicia mascarado; o olho mostra ou esconde. O valor carregado é limpo do campo após 60 segundos. Remover exige confirmação e remove somente aquele endpoint. Não apaga testes nem libera outra avaliação. Links são criptografados no banco; a listagem retorna apenas status, nunca o valor. A auditoria registra a modalidade e a ação, sem incluir o link secreto.

Salvar, carregar, mostrar e remover não disparam requisição ao fornecedor nem geram acesso. Os endpoints aceitos continuam sendo HTTPS em prpainel.online, caminho /api/chatbot/. A geração real precisa de resposta reconhecida, método/formato corretos e fluxo elegível. Configure método, campos e reconhecimento em Configurações → Fornecedor.

## Relação com o bot
Este ajuste é do catálogo administrativo solicitado. O fluxo compartilhado aprovado para Smart TV continua oferecendo Completo com adultos e Completo sem adultos. Cadastrar os links adicionais não publica automaticamente P2Power, PixelP2, música, aplicativos parceiros ou modalidade combinada no menu do cliente. Essas opções ficam cadastradas para a segmentação posterior por dispositivo e serviço. Evitamos oferecer música como teste de televisão ou confundir teste de aplicativo e teste de conteúdo.

O cadastro dos sete endpoints está implementado e persistente, e o gerador pode ler cada identificador. Não foi adicionado botão administrativo para gerar testes reais ou contornar a elegibilidade. Continua permitido um único teste por telefone novo; clientes atuais, antigos e quem já usou teste permanecem bloqueados. A confirmação do pagamento e entrega continuam conforme a versão anterior.

## Identidade aprovada
O projeto inclui o primeiro robô aprovado com SHELBY PLAY em destaque e BOT centralizado abaixo. A logo PNG com transparência está em app/static/shelby-play/shelby-play-bot-logo.png; o painel utiliza uma cópia WebP otimizada. Login recebe o cenário futurista aprovado, robô à esquerda, formulário HTML funcional, tema azul e dourado e botão de acesso dourado. O fundo foi separado da interface para permitir campos, responsividade e autenticação reais. Menu lateral, cabeçalho, rodapé e banner acompanham o nome da plataforma. Login, sessão e 2FA mantêm os mecanismos existentes.

Fundo WebP: cerca de 151 KB. Logo WebP: cerca de 246 KB. O PNG original transparente também está incluído no ZIP. Rotas de API, sessões, caminhos internos, credenciais, volumes e identificadores dos canais permanecem compatíveis.

## Validação
49 testes Python aprovados. Cobertura nova: sete modalidades, persistência criptografada, preservação de campos vazios, consulta e remoção com autenticação/CSRF, isolamento entre modalidades e ausência de chamadas/filas ao configurar. Revisão no navegador do login desktop/celular, novo catálogo, salvar lote e individual, olho, remover, persistência e telas de Configurações/Integrações sem erros JavaScript ou HTTP.

O aceite das credenciais pelo painel de revenda foi relatado pelo proprietário. Não houve chamada real a esse painel, envio de mensagens ou implantação no EasyPanel nesta revisão. A criação de acesso e seu retorno no chat ainda precisam ser validados com o fornecedor. O sistema não registra como sucesso uma geração que não foi observada.
