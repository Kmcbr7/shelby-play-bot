# Correção do menu do administrador — V1.8.6

- O avatar/nome no cabeçalho agora abre um menu acessível com opção **Sair da conta**.
- A saída usa a rota já existente `POST /auth/logout`, respeitando sessão e CSRF.
- Mantido o botão de saída anterior na parte inferior da barra lateral.
- Nenhuma regra de clientes, Pix, testes, Telegram ou WhatsApp foi alterada.
- Para verificar o login sem encerrar a sessão atual, abra `/login` em janela anônima.
- Faça backup antes de atualizar o EasyPanel. Preserve `/app/data` e variáveis.
