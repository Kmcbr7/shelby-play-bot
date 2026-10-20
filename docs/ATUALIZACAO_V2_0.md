# Shelby Play 2.0 — Painel, Marketing e Bots

## Atualizar no EasyPanel

1. Antes de atualizar, execute no console do serviço API: `python -m app.manage backup`. Guarde o backup, o volume completo e as chaves originais. O backup do banco não substitui a cópia dos comprovantes e sessões.
2. Extraia o ZIP. O `Dockerfile` fica na raiz do pacote. Envie o código novo em Fonte → Upload no serviço que já está instalado. Se o painel exigir tar.gz, use `deploy/shelby-play-codigo.tar.gz`.
3. Preserve ambiente, domínio, volume, `WORKER_TOKEN` e `ENCRYPTION_KEY`. Não substitua seu ambiente real pelo `.env.example`. Não apague o banco nem o volume.
4. Instalação em serviço único: mantenha builder `Dockerfile`, comando vazio, porta 8000, uma réplica, zero downtime desligado e volume em `/app/data`. O launcher existente inicia API, WhatsApp e Telegram juntos.
5. Se sua implantação ainda usa três serviços, preserve os Dockerfiles e comandos de cada um. Não execute workers duplicados. A migração para serviço único tem instruções específicas em `INSTALACAO_UNICA_EASYPANEL.md`.
6. Implante a nova versão e abra o painel. Se aparecer a interface anterior, faça atualização forçada no navegador (`Ctrl+F5`). O banco recebe as novas tabelas automaticamente, sem apagar dados. O login, papel de parede e banner da versão 1.9.1 foram preservados.

Credenciais administrativas existentes continuam valendo. Alterar `ADMIN_PASSWORD` do ambiente não redefine um administrador já cadastrado.

## Atualizar no Docker Desktop

Substitua o código na pasta atual preservando seu `.env`. Use o mesmo projeto Compose e volume da instalação anterior; mudar a pasta pode mudar o nome do projeto e criar um volume vazio.

```bash
docker compose up -d --build
```

Não execute `docker compose down -v`. A configuração existente de um serviço e volume é mantida. Uma instalação nova segue o README.

## Recursos desta versão

- Aparência consistente em desktop e celular, com navegação, tabelas, cartões e formulários reorganizados.
- Dashboard com clientes ativos, Pix em conferência, atendimentos e vencimentos em sete dias. Vendas de 30 dias usam pedidos aprovados e entregues pela data de criação do pedido, não a data bancária.
- Busca global por clientes, pedidos e testes. Listas paginadas consultam todo o banco, sem limite de 500 registros.
- Ficha do cliente com pedidos, testes e atendimentos; visualização do pedido e comprovante.
- Notificações de pendências com leitura persistida por administrador.
- Atendimento em caixa de entrada: assumir, pausar o bot daquela conversa, responder, retomar e resolver. Respostas do painel entram na fila do canal; sua entrega depende do worker e da conexão.
- Histórico de mensagens começa nesta atualização. Mensagens anteriores aparecem no resumo; respostas enviadas diretamente pelo aplicativo WhatsApp não são importadas para o painel.
- Configurações com abas e integrações em página própria. Segredos continuam protegidos nos campos existentes.

## Separação dos serviços

| Área | Responsabilidade |
| --- | --- |
| Conexões | QR Code, token do Telegram, estado da conta, atualização e desconexão |
| Bots e serviços | Ativar ou pausar o atendimento por canal e consultar disponibilidade |
| Marketing | Rascunhos, públicos, autorizações e descadastros |
| Integrações | Credenciais e integrações externas |

Pausar atendimento não desconecta a conta. Essa pausa suspende tanto o fluxo do bot quanto os envios pendentes pelo sistema nesse canal, inclusive respostas humanas do painel. Ao retomar, a fila pendente volta a ser liberada; mensagens recebidas durante a pausa não são reprocessadas automaticamente pelo fluxo. Pausar uma conversa individual continua disponível em Atendimento.

## Marketing disponível agora

Campanhas podem ser criadas, editadas, visualizadas e arquivadas. A prévia calcula pessoas com autorização expressa no canal e identidade vinculada, filtradas por clientes ativos, vencidos, sem assinatura ou todos os autorizados.

A autorização de WhatsApp é independente da autorização de Telegram. Cadastros, testes, compras ou mensagens recebidas não criam consentimento. Registre origem, data e referência da autorização. O sistema registra a ação em auditoria; o campo não verifica sozinho a prova de consentimento.

Mensagens exatas `SAIR`, `/sair`, `PARAR PROMOÇÕES`, `CANCELAR MARKETING` e `CANCELAR PROMOÇÕES`, sem diferenciar maiúsculas ou acentos, registram descadastro quando chegam ao endpoint de eventos, mesmo com o atendimento pausado. O acesso contratado permanece intacto. Contatos ainda não identificados são bloqueados por identidade de canal. Um administrador só deve registrar nova autorização quando o próprio cliente pedir expressamente e houver comprovação.

**Não há disparos, agendamento, importação de grupos nem envio em massa nesta versão.** Marketing aparece em Bots e serviços como Em preparação. Criar uma campanha não coloca mensagens na fila. As políticas e limites de entrega serão definidos na integração do motor de envio; APIs não oficiais não oferecem garantia contra bloqueio ou banimento.

## Multiconexão e grupos — próxima etapa

A versão continua com uma conta WhatsApp e um bot Telegram. Os workers ainda não implementam múltiplas sessões. Não existe alternância automática de números nem conexão exclusiva para Marketing.

A arquitetura prevista mantém contas centralizadas em Conexões, com nome, canal e finalidade. Cada serviço escolherá a conta que utiliza. Contas diferentes exigirão sessões e filas próprias; serviços na mesma conta terão um coordenador único de envio. Marketing terá grupos e públicos autorizados, com registro da permissão do administrador do grupo. Não é uma função ativada por este ZIP.

## Validação

37 testes automatizados aprovados: fluxo existente, autenticação, CSRF, consultas, paginação, métricas, notificações, consentimentos por canal, descadastro, rascunhos sem envio e migração repetida.

Revisão em navegador: desktop 1440px e celular 390px, páginas administrativas, busca, ficha, notificações, resposta de suporte, configurações, campanhas, consentimentos e pausa. Nenhum erro JavaScript ou HTTP nessa verificação local. Não foram executados webhooks reais do fornecedor, mensagens externas ou implantação no seu EasyPanel. A imagem Docker completa não foi construída neste ambiente.
