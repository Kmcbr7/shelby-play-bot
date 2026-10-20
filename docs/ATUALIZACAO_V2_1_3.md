# Shelby Play 2.1.3

Projeto completo incluindo todas as correções anteriores: rolagem do menu, abas Clientes e Contatos / interessados, multiconexão, marketing e formato das novas chaves sem prefixo.

## Alterações autorizadas
- Um ícone de olho à direita de cada chave permite exibir ou mascarar seu valor com um clique, de forma independente. O estado é indicado no botão e seu rótulo acessível.
- Gerar, carregar, substituir e revogar chaves não têm mais limite de operações por administrador autenticado. A restrição de 10 operações por minuto introduzida em 2.1.2 foi removida.
- Login/sessão, CSRF, criptografia, auditoria e confirmação para substituir/revogar continuam. Proteções de login permanecem separadas; uso ilimitado das chaves não significa operações sem autenticação.
- Copiar envia o valor completo para a área de transferência. Ele pode ser visto ao colar. Mascarar não remove a cópia. A tela limpa os valores após 60 segundos ou ao sair da janela; isso não limita a quantidade de operações.

## Instalação
Faça backup e preserve ENV, ENCRYPTION_KEY e volumes. Substitua o código pelo ZIP completo, implante com Dockerfile da raiz e atualize a página com Ctrl+F5. Nenhuma nova variável de ambiente é necessária. Para aplicar o formato sem marca a chaves antigas, use Substituir chaves depois de atualizar.

## Integração
A geração usa os links do fornecedor em Testes → Links internos de geração; reconhecimento da resposta em Configurações → Fornecedor. O Shelby Play envia a chamada para o fornecedor. Chaves próprias experimentais não conectam o painel de revenda, não concedem acesso administrativo e não abrem uma API pública. Essa validação real continua pendente e não é simulada por esta alteração.

## Verificação
48 testes Python aprovados, incluindo mais de 10 operações administrativas consecutivas sem bloqueio e rejeição de acesso sem sessão/CSRF. Revisão no navegador das ações de chaves em computador e celular, incluindo olho, cópia simulada, substituição e revogação. Não houve chamada ao revendedor, envio externo nem implantação no EasyPanel.
