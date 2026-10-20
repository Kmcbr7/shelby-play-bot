# Shelby Play Premium V1.8.4 — Portal de login

## Alteração
Apenas visual do login administrativo: fundo futurista azul e dourado aprovado, painel translúcido e responsividade. Formulário real com e-mail, senha e 2FA permanece intacto; sem simulação de usuário recente ou login sem senha.

## Atualização EasyPanel (3 serviços separados)
1. Faça backup atualizado do volume da API e registre suas variáveis de ambiente sem compartilhá-las.
2. Em `shelby-play-api`, mantenha o `Dockerfile.api`, faça upload deste ZIP e implante.
3. Não recrie o serviço, não altere volumes, segredos ou variáveis, nem reinstale workers.
4. Valide `/login` em janela anônima; teste login correto, senha incorreta e 2FA (se ativo).
5. Faça logout, teste no celular e no computador. O fundo é `/static/shelby-play/login-portal.webp`.
6. Se houver problema, use a implantação anterior no EasyPanel; preserve o volume.

## Escopo
Nenhuma modificação nas regras de testes, Pix, clientes, WhatsApp, Telegram, gerenciamento de chaves ou autenticação backend.
