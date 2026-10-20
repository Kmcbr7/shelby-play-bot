# Shelby Play Bot 2.2.6 — fluxo comercial e testes por dispositivo

## Atualizar no EasyPanel

Esta entrega contém o projeto completo. Na instalação existente com três serviços, envie o ZIP **somente ao serviço da API**, mantenha **Dockerfile.api** e implante. WhatsApp e Telegram não tiveram mudanças nos workers. Na instalação conjunta, atualize o serviço único mantendo o Dockerfile da raiz.

Faça backup do volume antes da atualização. Preserve ENV, volumes, ENCRYPTION_KEY, WORKER_TOKEN e configurações. Não há novas variáveis obrigatórias. A API adiciona automaticamente os campos de modalidades dos aplicativos e identificação dos pedidos de ativação. Não apague nem substitua o banco de dados.

Os links continuam nas mesmas chaves do banco. Nenhum endereço é transferido para outra modalidade. Os nove cartões e o link anterior sem adultos continuam preservados; os campos não precisam ser preenchidos novamente.

Após implantar, envie **Menu** e use os botões da mensagem nova. Não é necessário aguardar 10 minutos; esse intervalo trata apenas do reinício por inatividade.

## O que mudou

- Plano → quantidade quando aplicável → período → resumo com Contratar agora / Experimentar o serviço / Voltar aos planos / Menu principal. Removido o clique Entendi, continuar. Mensagens antigas continuam sujeitas à proteção de etapa.
- Experimentar aparece apenas para novo contato elegível, com geração habilitada e ao menos um link configurado. Sem configuração, aparece atendimento para consultar teste. Não aparece no menu principal.
- Smart TV: marca → aplicativo → modalidades configuradas do catálogo. Completo sem adultos é adicional quando seu link anterior está configurado.
- **Celular: Android ou iOS → aplicativo → P2Power, PixelP2 e TV + P2P**, apenas quando configurados. TV + P2P também fica disponível em Smart TV.
- TV Box: sistema → aplicativo → modalidades configuradas permitidas para o app. Computador: Windows/macOS/Linux → aplicativo → modalidades configuradas permitidas para o app.
- Os quatro dispositivos podem concluir a geração interna quando há app e modalidade disponíveis. Aplicativos desconhecidos, instalação não resolvida e falta de modalidade continuam encaminhando à equipe; não há aplicativo universal nem compatibilidade presumida.
- Em Aplicativos, um campo opcional com caixas de seleção permite restringir as modalidades compatíveis. A restrição do celular sempre prevalece. Sem seleção, os aplicativos existentes mantêm as modalidades permitidas para o dispositivo; nenhum cadastro é reescrito.
- Cadastro reaproveita nome e telefone conhecidos, solicita o que falta e confirma os dados junto ao resumo do pedido/teste. Telefone de contato digitado não equivale a telefone verificado para teste.
- Ativar aplicativo abre diretamente os aplicativos pagos disponíveis, com preços. Solicitar ativação coleta identificação do app por texto, conforme as instruções cadastradas. Dados ficam criptografados no pedido e disponíveis ao administrador autenticado em Ver pedido.
- Renovação mostra também o botão de atendimento. Troca de plano continua humana e não libera teste.
- Suporte tem opção específica de travamentos/conteúdo e verifica validade antes da orientação.
- Menus extensos são paginados para respeitar até dez opções por mensagem. WhatsApp mantém ListMenu e alternativa numerada; Telegram mantém botões e animação. WhatsApp continua sem GIF.

## Duração e classificação

A entrada se chama Experimentar o serviço porque nem toda modalidade tem a mesma duração. TV + P2P, PixelP2 e o combinado indicam 3 horas. Power Music indica 12 horas. Nas modalidades cujo nome não especifica duração, o bot orienta conferir o vencimento real recebido do fornecedor. Não converte automaticamente essas modalidades em testes de três horas.

Não classifica XC, Smarters, P2Power e demais modalidades como sem adultos: isso não foi informado no catálogo. Com adultos tem aviso 18+. O link sem adultos continua distinto.

## Roteiro para seu teste real

1. Confira em Configurações se a geração automática está habilitada. Em Testes, os links devem aparecer como Configurados.
2. Use um telefone novo que nunca contratou nem solicitou teste. Não apague histórico para repetir.
3. Envie Menu → Planos e contratação → Start → 30 dias → Experimentar o serviço.
4. Smart TV → marca → Já tenho aplicativo / Preciso instalar → aplicativo → Escolher teste → modalidade → completar e confirmar cadastro.
5. Verifique se a resposta contém os dados reais de acesso. Para testar o caminho de celular com geração real, use outra identidade nova elegível: um único teste vale para todos os dispositivos e canais.
6. Celular oferece P2Power / PixelP2 / TV + P2P conforme os links e eventuais restrições do app. iOS exige app compatível cadastrado; não recomendamos instalar aplicativo Android no iPhone.
7. Depois da resposta: Como acessar / Contratar meu plano / Preciso de ajuda / Menu principal. Contratar retoma o plano escolhido antes do teste.
8. Se houver timeout ou resposta desconhecida, o registro fica em conferência. Não há repetição automática: o fornecedor pode ter criado o acesso apesar do erro.

## Verificação e limites

94 testes Python e 11 testes Node aprovados. Percursos completos WhatsApp e Telegram incluem todas as nove modalidades e a anterior sem adultos em Smart TV, três modalidades de celular, TV Box e computador; fornecedor simulado verifica o endereço exato e bloqueio de repetição. Verificadas contratação/Pix, dados de ativação criptografados, autenticação administrativa, paginação, botões antigos e preservação do histórico.

QA de navegador em desktop e celular: cadastro de aplicativo com seleção de modalidades e dados de ativação no pedido, sem erros JavaScript e sem largura excedente. Nenhuma chamada real ao fornecedor, mensagem real, alteração do banco remoto ou implantação no EasyPanel. Imagens do login e workers preservados. A imagem Docker não foi construída neste ambiente; a implantação será validada no seu EasyPanel.

Pagamento continua com Pix manual e conferência humana; licença de app é ativada pela equipe. Esta atualização não cria integração bancária nem automatiza portais de licença sem API.
