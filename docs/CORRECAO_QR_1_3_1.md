# Shelby Play 1.3.1 — QR e status da conta

Correção baseada no log do PC: sessão Unpaired e aguardando QR, enquanto o painel indicava conectado.

- Aceita QR em PNG base64 quando o callback não traz urlCode.
- Marca conectado somente após isAuthenticated, isLoggedIn e número válido da conta.
- Estados de transporte não confirmam autenticação.
- Lê número em objeto ou string retornados por getWid.
- Usa a versão atual do WhatsApp Web sem fixar a versão indisponível citada no log.

## Aplicar apenas esta correção

1. Na pasta ATUAL do Shelby Play: `docker compose stop whatsapp`.
2. Extraia o ZIP novo em outra pasta. Copie somente `SHELBY_PLAY_PREMIUM/workers/whatsapp/index.js` para `workers/whatsapp/index.js` da pasta atual, substituindo o arquivo. A paleta e o favicon da versão 1.3 são mantidos.
3. Execute `docker compose up -d --no-deps --build --force-recreate whatsapp`.
4. Abra o painel, use Ctrl+F5 e clique em Atualizar. Quando aparecer o QR, leia pelo celular. Se necessário, clique em Gerar QR Code. Sessão autenticada salva pode reconectar sem QR, mas deve mostrar o número da conta.

Se o bloqueio Singleton do container antigo reaparecer, com WhatsApp parado execute:

`docker compose run --rm --no-deps --entrypoint sh whatsapp -c "rm -f /app/data/browser/SingletonLock /app/data/browser/SingletonCookie /app/data/browser/SingletonSocket"`

Depois ligue o WhatsApp novamente. Não apague o perfil completo ou volumes.

## Verificação

5 testes Node novos passaram, cobrindo QR base64 sem urlCode, sessão não autenticada com transporte conectado, identidade em objeto, expiração e número inválido. 20 testes Python passaram. Esses testes usam respostas simuladas; o pareamento real deve ser confirmado no PC. Docker indisponível no ambiente de validação. Nenhum endpoint do fornecedor foi chamado.
