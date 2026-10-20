# Shelby Play Bot 2.2.7 — Experimentar direto e conferência de testes

## O que a imagem confirma

A mensagem mostrava uma solicitação em conferência. Isso não comprova que o cliente recebeu ou usou acesso, nem permite concluir que o fornecedor deixou de gerar. A instalação remota não foi consultada. A correção distingue solicitação, tentativa sem confirmação, falha antes do envio e acesso recebido.

## Menu e sequência atualizados

✨ Conhecer a Shelby Play
🎁 Experimentar
💳 Planos e contratação
📺 Ativar aplicativo
🔄 Renovar acesso
🛠 Suporte

Experimentar agora é uma entrada própria. Não exige escolher plano ou período. Continua disponível como atalho no resumo dos planos para contatos elegíveis.

Experimentar → verificar número quando necessário → dispositivo → marca/sistema → aplicativo/instruções → modalidade configurada → completar e confirmar dados → chamada interna → dados de acesso no chat.

- Smart TV: modalidades cadastradas no painel; sem adultos aparece quando seu link anterior está configurado.
- Celular: P2Power, PixelP2 e TV + P2P.
- TV Box / computador: catálogo permitido para o aplicativo configurado.
- TV + P2P aparece em Smart TV e celular.
- Compatibilidade e restrições por app continuam respeitadas. Sem aplicativo compatível conhecido, a equipe orienta antes da geração.
- Durações: TV + P2P, PixelP2 e combinado indicam 3h; Power Music indica 12h. Demais modalidades seguem vencimento real informado pelo fornecedor.

Depois do acesso: Como acessar / Contratar meu plano / Preciso de ajuda / Menu principal. Quem entrou direto em Experimentar escolhe plano ao contratar. Quem entrou pelo resumo retoma o plano selecionado.

## Regra de segurança

Um acesso gratuito gerado por número verificado. Clientes atuais/antigos/vencidos e contatos com acesso já recebido continuam bloqueados, mesmo trocando canal, dispositivo ou modalidade.

- Aguardando processamento: ainda sem confirmação.
- Em processamento: solicitação assumida pelo gerador, sem confirmação final.
- Sem confirmação (review): houve tentativa e é necessário conferir no fornecedor. Não repetir automaticamente.
- Gerado: credenciais reconhecidas e recebidas, ou acesso encontrado e registrado pela equipe.
- Não gerado: falha de configuração antes de iniciar HTTP, ou confirmação administrativa de ausência de acesso após consultar o fornecedor. Não consome o único acesso gratuito.

Falhas depois de iniciar a requisição, inclusive timeout e resposta não reconhecida, ficam em conferência. Erros comprovados antes do envio preservam o direito ao teste. Tentativas e diagnósticos são registrados, sem guardar links secretos no histórico. A mesma reserva só pode ser assumida uma vez por workers concorrentes.

## Resolver o registro da imagem

1. Após atualizar, abra Testes → localize seu contato → Gerenciar teste.
2. Consulte o painel de revenda para verificar se algum acesso foi criado.
3. Se existir acesso, use Registrar acesso encontrado, com os dados e vencimento reais. Não gere novamente.
4. Se nenhum acesso foi criado, use Confirmar que não houve geração, registre o resultado da conferência e marque a confirmação. Clientes e acessos já recebidos não podem ser liberados por esta ação.
5. Depois, envie Menu ao bot e entre em Experimentar.

Registros antigos sem diagnóstico detalhado continuam sem confirmação até esta conferência. A atualização não limpa automaticamente seu banco e não afirma que a integração remota esteja validada.

## Limpar a lista

A ação Arquivar não gerados remove da lista ativa somente as solicitações comprovadamente não geradas. Também há arquivamento individual em Gerenciar teste. Registros ficam acessíveis pelo filtro Arquivados, com opção de restaurar.

O banco e os históricos não são apagados. Reservas pendentes, tentativas sem confirmação e acessos gerados não são limpos por esta ação. Uma nova tentativa permitida reutiliza o registro não gerado, preservando o histórico das tentativas e retornando à lista ativa. Não há geração automática apenas por arquivar ou confirmar ausência.

## Atualizar no EasyPanel

Envie este ZIP completo ao serviço API, mantenha Dockerfile.api e implante. Preserve ENV, volumes, ENCRYPTION_KEY e WORKER_TOKEN. Não há nova variável obrigatória. A migração adiciona automaticamente o histórico de tentativas e o campo de arquivamento.

Os workers não mudaram: WhatsApp mantém texto/ListMenu e alternativa numerada; Telegram mantém botões e animação. Não é necessário reenviar aos workers. Instalação única: atualize o serviço único com o Dockerfile da raiz. Faça backup do volume antes da atualização.

Depois da implantação, envie Menu. Não é preciso aguardar dez minutos. Use a entrada Experimentar da mensagem nova.

## Acesso do administrador e contatos

O painel mantém os controles administrativos existentes, sem o antigo limite de operações de chaves próprias. Sessão, autenticação e proteções do login continuam ativas. Fornecedor, plataformas e serviços externos mantêm seus próprios limites.

Não é necessário cadastrar seu número/ID para entrar no painel. O ID Telegram em Configurações serve para alertas internos. WhatsApp conecta por QR e o bot Telegram por token. O login do painel não identifica automaticamente o proprietário dentro de um chat. Esta versão não cria uma exceção de testes ilimitados para números pessoais: o número do administrador segue a política de cliente ao conversar com o bot.

## Verificação

109 testes Python e QA de navegador desktop/celular aprovados: teste direto sem plano, geração interna simulada, reserva concorrente única, política por número, distinção de falhas, conferência manual validada, arquivamento sem exclusão e retomada somente de tentativa não gerada. Os 11 testes Node dos workers permanecem aprovados; workers preservados.

Sem chamadas reais ao fornecedor, mensagens reais, acesso ao banco remoto ou implantação neste ambiente. Sem construção da imagem Docker neste ambiente. Pagamento Pix e ativação de licença continuam com conferência/execução humana, conforme a estrutura anterior.
