# Shelby Play 1.4 — conexões e atendimento

Pare o sistema com `docker compose stop`. Copie os arquivos desta versão sobre a pasta existente, preservando o seu .env. Execute `docker compose up -d --build`. No navegador pressione Ctrl+F5.

Não use `docker compose down -v`: isso apaga os volumes.

WhatsApp e Telegram: conectar, atualizar, pausar/ativar atendimento, desconectar e apagar sessão com confirmação. Pausar mantém a conexão, bloqueia novos eventos e preserva a fila de saída. Ao ativar, mensagens já na fila podem ser entregues. Mensagens recebidas durante a pausa não iniciam atendimento automático.

Apagar sessão no WhatsApp encerra o navegador antes de remover o perfil e a pasta do token. Não remove clientes, pedidos ou eventos já recebidos. Telegram usa token, não QR: apagar sessão limpa o cursor local e desconecta, preservando o token. Ao reconectar, atualizações pendentes podem reaparecer; eventos já processados têm deduplicação.

Correções: confirmação baseada em autenticação e prontidão da sessão; conta com identificador LID não depende de número para liberar a fila; encerramento do navegador nos sinais do Docker; remoção de trava antiga de outro container antes da inicialização. Execute somente uma instância WhatsApp por volume de sessão.

Testes automatizados não substituem pareamento real: após atualizar, confira o estado Conectado e envie oi de outro número. Se a sessão existente estiver válida, não é necessário gerar outro QR. Se não conectar, envie os logs recentes do serviço WhatsApp.
