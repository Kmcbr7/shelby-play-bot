# Histórico: substituído pela 2.1.3

O limite administrativo descrito abaixo foi removido por solicitação do proprietário; cada chave agora possui ícone de olho. Veja ATUALIZACAO_V2_1_3.md.

# Shelby Play 2.1.2

Inclui todo o projeto 2.1.1: menu lateral com rolagem independente, Clientes separados de Contatos / interessados, dashboard corrigido, histórico de teste único preservado e orientação correta da integração. Marketing e multiconexão da 2.1 também permanecem.

## Atualizar
Faça backup do volume/banco e do ambiente no EasyPanel. Substitua o código e implante com o Dockerfile da raiz, mantendo ENV, ENCRYPTION_KEY, banco e volumes existentes. Não reinicialize os dados. Atualize a página com Ctrl+F5.

## Credenciais próprias
Novas App Keys: 12 dígitos aleatórios. Novas Auth Keys: 32 caracteres aleatórios de fonte criptograficamente segura, sem prefixos da marca. App Key é identificador; Auth Key é segredo. Não são senha do administrador nem credenciais do fornecedor.

Chaves antigas NÃO são substituídas automaticamente. Após atualizar, use Integrações → Substituir chaves para aplicar o novo formato. Isso remove os valores antigos do armazenamento ativo. Como as chaves anteriores apareceram em print, substitua-as antes de qualquer uso real. Backups antigos podem conter cópias criptografadas das chaves antigas.

A interface mantém valores mascarados por padrão. Carregar chaves permite copiar cada campo e exibir ou mascarar os valores. Após 60 segundos ou ao sair da janela, os valores são removidos da tela. Ocultar chaves remove imediatamente. A cópia continua na área de transferência do dispositivo até ser substituída; o sistema não promete apagá-la.

Revogar chaves exige confirmação explícita e remove ambas do armazenamento ativo. Criar, substituir, carregar e revogar exigem sessão administrativa e CSRF. O limite dessas operações é de 10 por administrador por janela de 60 segundos, persistido no banco e compartilhado entre sessões do mesmo administrador. Operações são auditadas sem os valores secretos. As chaves permanecem criptografadas no banco e respostas sensíveis usam Cache-Control: no-store.

## Sentido da integração e limites atuais
A geração de teste é uma chamada de saída do Shelby Play para o fornecedor. O código existente aceita apenas HTTPS no host prpainel.online e caminho /api/chatbot/, não segue redirecionamentos e impõe timeout. Não é necessário fornecer acesso administrativo ao revendedor.

Não existe API pública autenticada por App Key/Auth Key nesta versão. Criar essas chaves não abre rotas, não conecta o fornecedor e não permite acessar o painel administrativo ou os workers. Esses acessos continuam usando sessão administrativa ou o token interno de worker, respectivamente. Os links de geração do fornecedor continuam configurados em Testes; o formato da resposta fica em Configurações → Fornecedor.

Se uma API de entrada ou webhook for necessária futuramente, deve ser implementada com validação de credenciais, permissões limitadas por operação, revogação efetiva, limites próprios de requisição e auditoria; notificações devem ter autenticação e proteção contra repetição. Nenhum desses endpoints públicos é aberto por esta atualização. As chaves experimentais não são encaminhadas ao revendedor pelo gerador de testes.

Não há promessa de imunidade a ataques. Autenticação externa real e compatibilidade com o fornecedor serão validadas durante a integração; a atualização não fez chamadas ao revendedor nem mudou a configuração do seu EasyPanel.

## Validação
48 testes Python aprovados, incluindo formato, criptografia, ausência de segredo em configurações/auditoria, substituição, revogação, limite e rejeição do uso das chaves como login ou autenticação de worker. Navegador: gerar, carregar, mascarar/exibir, copiar com clipboard simulado, limpar ao sair da janela, substituir e revogar; desktop e celular sem erros JavaScript/HTTP. O fluxo comercial e as regras de teste não foram alterados.
