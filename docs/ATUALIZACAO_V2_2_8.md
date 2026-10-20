# Shelby Play Bot 2.2.8 — Contatos Master e perfil

## Atualizar e cadastrar seus contatos

1. Envie este ZIP completo somente ao serviço API do EasyPanel, mantenha Dockerfile.api e implante. Preserve ENV, volumes, ENCRYPTION_KEY e WORKER_TOKEN. Na instalação conjunta, mantenha o Dockerfile da raiz.
2. Acesse o painel e clique no seu perfil no canto superior direito → Contatos Master.
3. Marque Habilitar Área Master. Preencha seu WhatsApp com DDI e DDD e seu ID numérico pessoal do Telegram. Para obter o ID, envie /me ao bot Telegram. Não use @apelido ou ID de grupo. Pode preencher somente o canal que deseja usar; um contato por linha.
4. Salve e envie /master ou Menu ao bot a partir do contato cadastrado.

Não envie números, senhas ou códigos ao desenvolvedor. Os campos começam vazios; nenhum contato vem autorizado no pacote. Não há nova variável obrigatória de ambiente. Não é necessário atualizar os workers, que foram preservados.

## Seu contato como Master

O número verificado do WhatsApp ou ID pessoal do Telegram, quando cadastrados e habilitados, recebem Área Master. Nome, apelido, número escrito no texto e telefone de contato do cadastro não concedem privilégios. O reconhecimento também considera conexões adicionais, usando a identidade pessoal entregue pelo worker.

Área Master:
- Validar fluxo de teste: percorre os dispositivos e aplicativos do fluxo comercial com geração registrada como validação Master. Não exige cadastro de cliente/e-mail ou compartilhamento de telefone para um ID Telegram Master já autorizado.
- Validar modalidade: escolhe diretamente um dos links configurados, para conferir a integração com o fornecedor.
- Minhas validações: apresenta as últimas dez gerações e situações deste contato nesta conexão.
- Diagnóstico: informa estados recentes de conexão e quantidade de modalidades configuradas; não exibe segredos.
- /master ou Menu permite retomar sua própria conversa após uma pausa de atendimento humano. Não reativa serviço desconectado ou desabilitado globalmente.

As validações Master não têm limite de quantidade neste sistema. Uma solicitação em processamento impede cliques duplicados simultâneos; concluída a tentativa, o Master pode iniciar outra explicitamente. Não há repetição automática após erro. Validações usam os links reais e podem consumir recursos do fornecedor; os limites do fornecedor e das plataformas permanecem externos ao bot.

O Master pode validar links configurados mesmo com os testes públicos desabilitados. O histórico anterior de cliente/teste do proprietário não é apagado nem alterado. As validações ficam em tabela e histórico próprios, separados dos testes de clientes. Ao remover seu contato ou desabilitar o acesso, a exceção deixa de valer; solicitações ainda não iniciadas são canceladas, e novos dados de acesso não são enfileirados após a revogação. Mensagens já entregues ao canal não podem ser apagadas por essa ação.

Para clientes comuns, continua um único teste gratuito por número verificado. Clientes atuais, antigos ou com teste já recebido permanecem bloqueados. O Master não cria novos testes ilimitados para números de clientes nem entrega sessão administrativa do painel pelo chat. A gestão de clientes, pedidos, preços e integrações continua no painel.

## Menu superior direito e perfil

- Meu perfil: editar nome e e-mail de acesso. Alterar e-mail exige a senha atual; nomes aparecem no cabeçalho e no perfil.
- Contatos Master: cadastrar, habilitar e remover as identidades autorizadas no bot; abrir o histórico Master.
- Segurança: trocar senha com confirmação e senha atual; consultar situação de 2FA. A troca de senha encerra as outras sessões do mesmo administrador e mantém a atual.
- Sair da conta: encerra a sessão atual.

O formulário informa erros na mesma tela. Contatos Master também ficam disponíveis em Configurações → Segurança. Os dois acessos usam os mesmos dados, sem duplicar cadastros. O ID Telegram de alertas continua independente: cadastrá-lo somente para notificações não concede Master.

## Fluxo e aparência preservados

Mantidos o menu Experimentar direto da 2.2.7, modalidades de Smart TV e celular (P2Power, PixelP2 e TV + P2P), conferência de não geração e arquivamento com histórico. WhatsApp continua com ListMenu/alternativa numerada e sem GIF; Telegram mantém botões/animação. Login, marca e imagens aprovadas preservados.

Também corrigida a navegação numerada após o retorno do fornecedor: as opções da resposta passam a ser as opções atuais da conversa quando a geração ainda é a etapa pendente. A resposta automática respeita a pausa humana.

## Verificação

135 testes Python e 11 testes Node aprovados. Incluem identificação Master por canal, bloqueio de falsificação por texto/apelido, chamadas repetidas ao fornecedor simulado sem modificar testes de clientes, revogação antes/durante geração, duplicação de cliques, retomada da própria conversa, reinício, autenticação/CSRF, perfil e troca de senha.

QA de navegador: cadastro de contatos Master, edição de perfil, nome no cabeçalho, menu superior e troca de senha com erro na mesma tela; desktop e celular sem erros JavaScript e sem largura excedente.

Sem chamadas ao fornecedor real, mensagens reais, acesso ao banco remoto ou implantação neste ambiente. A imagem Docker não foi construída aqui. O pacote inclui todos os códigos, arquivos Docker e documentação.
