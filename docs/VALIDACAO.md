# Verificação desta entrega

Realizada localmente, sem acessar endpoints de geração e sem conectar contas do proprietário.

## Verificado

- 14 testes automatizados: reserva atômica contra testes simultâneos; bloqueio entre opções e canais; clientes antigos; timeout de conversa preservando histórico; deduplicação de eventos; autenticação/CSRF/Origin; comprovante sem liberação; parser de resposta; criptografia e senha; horário de domingo; lease da fila; bloqueio de tentativas; timeout do fornecedor sem retry; 2FA com proteção contra reutilização.
- Importação do pacote WPPConnect 2.3.4 e disponibilidade de create, sem iniciar sessão.
- Sintaxe Python e JavaScript.
- Instalação npm ci --ignore-scripts, com package-lock.json incluído. Na instalação real, npm ci instala também o navegador se necessário fora de Docker.
- Navegador local: login, navegação das telas e cadastro de cliente. Sem erro JavaScript nos fluxos exercitados.
- Layout verificado em 1440×1000 e 390×844; sem rolagem horizontal global nas telas verificadas. Tabelas extensas têm rolagem própria.
- Capturas do painel em docs/previews. São ilustrações com banco de teste local, sem os dados do proprietário.

## Atualização visual 1.1

Login centralizado; paleta azul/violeta/dourado; arquivos CSS e JavaScript exclusivos da Shelby Play; revalidação de cache. Teste adicional confirma os novos assets, o CSS servido corretamente e cabeçalhos de cache.

## Não executado externamente

- Chamadas às quatro URLs do fornecedor, por instrução do proprietário.
- ListMenu real no WhatsApp, envio/recebimento real no Telegram, QR de uma conta real.
- Build e execução em Docker: não há Docker daemon disponível neste ambiente. Os arquivos foram preparados para Docker Desktop/EasyPanel, mas precisam ser executados na máquina do proprietário.
- Processamento real de Pix (fluxo manual), ativação paga no fornecedor e licenças de apps.

O pacote não contém dados fictícios de acesso nem simula confirmação financeira real. A API do fornecedor deve ter seu formato de resposta configurado antes de habilitar geração.

Não foi realizada auditoria de segurança externa. Dependências transitivas de automação do WhatsApp incluem pacotes legados; mantenha o worker isolado e acompanhe atualizações do WPPConnect.

## Validação da atualização 1.2

20 testes Python passaram, incluindo preservação da conexão antiga na migração, com autenticação/CSRF, comando de conexão reservado uma vez, prevenção de ações concorrentes, expiração de QR sem prolongamento pelo heartbeat, token cifrado e ausente nas respostas do painel, Telegram simulado conectado/desconectado e aguardando token. Teste Node com cliente simulado: QR PNG branco/preto com margem, renovação solicitada, limpeza do QR após conexão e logout/pausa persistente. QR e pareamento com conta real ainda precisam ser conferidos no PC. Instalação das dependências Node pelo lockfile concluída. Nenhum endpoint do fornecedor foi chamado.

## Validação 1.3

20 testes Python passaram. Scripts JavaScript passaram no node --check. Chromium validou login, painel e conexões em 1440x1000 e 390x844, sem erros JavaScript ou rolagem horizontal. Token Telegram foi configurado pelo formulário e comandos de conexão WhatsApp/Telegram chegaram à fila de workers simulados. Favicon foi servido e referenciado nas duas páginas. Capturas em docs/previews com sufixo 1-3; banco temporário de teste não acompanha o ZIP.

Compose agora inicia os dois workers por padrão sem flags de perfil; permissões do Dockerfile WhatsApp são ajustadas apenas na pasta de sessões, reduzindo o tempo de build. Docker indisponível no ambiente: build e pareamento externo continuam sujeitos à verificação no PC.
