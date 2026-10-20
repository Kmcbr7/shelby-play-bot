# Shelby Play 2.1 — Marketing real, multiconexão e gestão

## Atualização no EasyPanel

1. No console da API execute `python -m app.manage backup`. Guarde o volume completo e as chaves originais, além do backup do banco.
2. Envie o ZIP novo em Fonte → Upload no serviço existente. Se pedir tar.gz, use `deploy/shelby-play-codigo.tar.gz` incluído. O Dockerfile está na raiz.
3. Preserve ambiente, domínio, WORKER_TOKEN, ENCRYPTION_KEY e volume. Não copie `.env.example` por cima de suas configurações reais.
4. Para execução completa em um serviço, use o Dockerfile da raiz, comando vazio, porta 8000, uma réplica, zero downtime OFF e volume `/app/data`. API, workers principais e supervisor de contas adicionais iniciam juntos.
5. Não mantenha workers antigos conectados às mesmas contas em paralelo. Se ainda usa três serviços separados, siga a migração de `INSTALACAO_UNICA_EASYPANEL.md`, preservando os volumes. Workers antigos separados não executam o novo supervisor automaticamente.
6. Implante e atualize o navegador com Ctrl+F5. O banco é migrado automaticamente, sem apagar dados. As credenciais administrativas permanecem.

No Docker Desktop: substitua o código da pasta existente, preserve seu `.env` e projeto Compose e execute `docker compose up -d --build`. Não use `down -v` nem troque o volume por um vazio.

## Como testar primeiro

1. Crie em Conexões uma conta adicional, com finalidade Marketing. Use um número/bot de teste exclusivo, diferente da conta principal.
2. WhatsApp: abra Gerenciar conexão, gere o QR Code e leia pelo celular. Telegram: cadastre o token de um bot exclusivo do BotFather e conecte.
3. Habilite Marketing nessa conta em Bots e serviços.
4. Abra Marketing → Grupos e públicos. Escolha a conta e clique em Sincronizar grupos; depois Atualizar lista. Registre a autorização do administrador do grupo.
5. Crie uma campanha curta, escolha o canal e clique em Agendar envio. Escolha a conta, destino Grupos e marque apenas um grupo seu de teste.
6. Confira público, início, intervalo, limite diário, horários e dias. Confirme o agendamento. O início usa o horário do computador; a janela diária usa Brasília.
7. Acompanhe no relatório: na fila, em envio, enviado, ignorado, falhou ou conferir entrega. Pause ou cancele se necessário.

O envio é real após confirmar o agendamento. Não há campanha de exemplo ativa nem envio automático na instalação.

## Contas por serviço

As duas conexões principais existentes são preservadas para o atendimento original. A multiconexão acrescenta contas com nome, canal e finalidade Atendimento, Marketing ou Ambos. Cada conta adicional tem processo de worker, pasta de sessão e fila próprias. As contas ficam centralizadas em Conexões; os serviços têm atalhos para gerenciá-las.

O mesmo token Telegram não pode ser cadastrado duas vezes. Uma identidade já conectada em outra conta é recusada ao ser reconhecida pelo heartbeat. Use números e bots exclusivos, sem reaproveitar o mesmo pareamento em processos diferentes. Cada conta WhatsApp utiliza um navegador; a capacidade do servidor depende das contas simultâneas. O limite administrativo inicial é 20 contas adicionais.

Bots e serviços permite ativar/pausar Atendimento e Marketing separadamente, ver conexão, grupos, atividade, filas e comandos. O worker adicional pode ser reiniciado sem apagar sua sessão. O supervisor reinicia workers adicionais que encerram e respeita a solicitação de reinício pelo painel.

Pausar Atendimento suspende o fluxo comercial e sua fila. Respostas de inscrição/descadastro do canal de Marketing continuam independentes. Pausar Marketing suspende campanhas; habilitar novamente libera os envios restantes segundo o agendamento. Uma mensagem já iniciada pode concluir após a pausa.

## Grupos reconhecidos e seleção

WhatsApp sincroniza os grupos reconhecidos pela conta autenticada e atualiza a lista periodicamente. O cadastro não implica autorização. Para cada grupo, registre origem, data e referência da permissão de divulgação. A campanha aceita apenas os grupos disponíveis e autorizados daquela conexão.

Telegram não oferece lista global de todos os grupos de um bot. O sistema reconhece grupos por mensagens/eventos de participação recebidos; você também pode informar o ID para verificação. Adicione o bot ao grupo. O worker verifica participação e permissões antes de registrar disponibilidade. Sincronizar revalida grupos já conhecidos. Não entra em grupos por convite automaticamente.

A revogação da autorização retira os envios ainda pendentes. Mudanças de permissões da plataforma podem ocorrer após a sincronização: se uma postagem for recusada, o relatório registra falha e a campanha pausa.

## Pessoas autorizadas

A autorização é específica por canal. Comprar, testar ou iniciar conversa não autoriza promoções.

Na conta de Marketing, o contato pode enviar `QUERO RECEBER`. No Telegram, se ainda não identificado, o bot pede o próprio contato pelo botão; compartilhar o telefone sozinho não autoriza campanhas. O cliente precisa confirmar `QUERO RECEBER`. Também é possível registrar uma autorização comprovada pelo painel.

`SAIR`, `/sair`, `PARAR PROMOÇÕES`, `CANCELAR MARKETING` ou `CANCELAR PROMOÇÕES` registram descadastro. Os workers continuam recebendo esses pedidos mesmo com o fluxo de atendimento pausado. Um descadastro não cancela o acesso contratado.

Campanhas individuais usam somente pessoas autorizadas que iniciaram contato e têm identidade vinculada à conexão escolhida. O Telegram não permite que um bot novo inicie conversa privada com alguém que nunca falou com ele. Não há importação indiscriminada de telefones para disparo.

## Agendamento e controles de envio

- Início imediato ou data/hora futura.
- Intervalo configurável: 30 a 86.400 segundos; padrão 60 segundos.
- Limite diário configurável: 1 a 1.000 tentativas; padrão 100.
- Janela de horário e dias da semana, em Brasília. Intervalos que atravessam a meia-noite devem ser divididos em campanhas/janelas separadas.
- Coordenação por conexão: apenas uma mensagem de campanha em andamento. Entre campanhas ativas/pausadas, o menor limite diário e maior intervalo prevalecem. O contador soma tentativas de todas as campanhas da conta no dia.
- Filas comerciais e respostas de inscrição/descadastro têm prioridade antes da próxima mensagem de campanha.
- Consentimento, disponibilidade e autorização dos grupos são rechecados antes de cada envio.
- Pausa, retomada, cancelamento e relatório persistentes.

Uma falha pausa a campanha. Se o worker não confirmar em até 120 segundos, a operação fica em Conferir entrega e a campanha pausa: o envio pode ter ocorrido. Não há repetição automática nesses casos. Retomar continua destinos pendentes, sem repetir falhas ou operações incertas. Após conferir manualmente o chat, uma nova campanha pode ser criada se necessário.

Envio confirmado significa que a plataforma aceitou a operação, não que todas as pessoas visualizaram ou leram. Não existe garantia de entrega exatamente uma vez em APIs externas sem idempotência. Os controles não garantem ausência de banimento; a plataforma pode recusar postagens ou limitar uma conta.

## Clientes, Pedidos e Testes

Pedidos é o novo nome da página; o processamento de Pix manual permanece.

Clientes tem Excluir da lista e Restaurar. É exclusão lógica: preserva o cadastro e telefone, pedidos e histórico de teste, retira da lista ativa e descadastra de promoções. Restaurar não recria autorização de Marketing. Não é eliminação definitiva de dados pessoais. Esse tratamento evita liberar um segundo teste ao excluir e recadastrar o mesmo número.

Testes tem Gerenciar teste, dados retornados pelo fornecedor, ficha do cliente, registrar dados confirmados em caso de conferência e Encerrar no fluxo local. Dados manuais devem vir de um teste realmente gerado no fornecedor; esse registro não executa webhook nem cria outro teste. Solicitações em andamento não podem ser alteradas até concluírem. Encerrar localmente não revoga o acesso no painel do fornecedor. A integração de revogação depende de uma API fornecida por ele e não é simulada.

Não há botão de apagar o histórico de testes ou conceder outro teste ao mesmo cliente.

## Validação e limites do teste

46 testes Python e 10 testes Node aprovados. Cobrem o fluxo existente, autenticação/CSRF, migrações, multiconexão, filas isoladas, QR Code, inscrição/descadastro, seleção de grupos, revogação, agendamento, intervalo, horário, limite diário após confirmação e operações sem ACK. O worker Telegram percorreu envio e confirmação com uma plataforma HTTP simulada; o worker WhatsApp foi testado com cliente simulado.

Revisão no navegador em desktop 1440px e celular 390px: 13 páginas, criar conexão, ativar Marketing, seleção de grupos, agendamento, pausa/relatório, clientes e testes. As telas e chamadas locais foram verificadas sem erros JavaScript/HTTP.

Não houve envio a contas ou grupos reais, chamada de webhooks do fornecedor nem implantação no seu EasyPanel. A imagem Docker completa não foi construída neste ambiente. O teste final de autenticação, permissões e entrega precisa ser feito com suas contas. Integrações bancárias automáticas e o bridge experimental continuam com as limitações documentadas anteriormente.
