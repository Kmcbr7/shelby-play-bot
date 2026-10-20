# Shelby Play Bot 2.2.1

## Atualizar
Faça backup do volume/banco e ENV no EasyPanel. Substitua o código pelo ZIP completo e implante preservando ENV, ENCRYPTION_KEY, sessões e volumes. Na instalação separada de API, Telegram e WhatsApp, mantenha o Dockerfile já configurado em cada serviço: Dockerfile.api na API, Dockerfile.telegram no Telegram e workers/whatsapp/Dockerfile no WhatsApp. A opção Dockerfile da raiz continua sendo o modo de instalação conjunta; não altere o modo da instalação existente durante esta atualização. Nenhuma variável nova é necessária. Atualize o navegador com Ctrl+F5.

## Mesmo modelo, nove modalidades
A página Testes mantém o modelo aprovado de cartões, cores, campos e botões: status, olho, Carregar salvo, Salvar link, Remover e salvamento em conjunto. Ordem e nomes do fornecedor:

1. IPTV POWER - ⚡ IPTV + P2P - TESTE 3 HORAS
2. IPTV POWER - ⚡ TESTE COMPLETO C/ ADULTO
3. IPTV POWER - ⚡ TESTE MODELO XC
4. IPTV POWER - ⚡ TESTE SMARTERS
5. IPTV POWER - ⭐⭐ IPTV 2 TELAS + PIXELP2 2 TELAS ⭐⭐ - 3 HORAS
6. IPTV POWER - 🤝 TESTE APLICATIVOS PARCEIROS 🤝
7. P2POWER - 🔥 P2POWER
8. PIXELP2 - 🔥 PIXELP2 3H TESTE
9. POWER MUSIC - 🎵⚡ POWER MUSIC TESTE 12H

Os campos novos IPTV + P2P, Modelo XC e Smarters iniciam pendentes. As modalidades existentes mantêm seus identificadores e links, mesmo com nomes atualizados. Preencha somente os links correspondentes; vazio preserva o cadastro.

## Configuração anterior preservada
Completo sem adultos saiu da lista principal solicitada, mas seu endpoint não foi apagado nem reaproveitado. Está em Configuração anterior preservada, recolhida abaixo dos nove cartões. O fluxo existente do bot para Smart TV ainda usa esse endpoint. Você pode carregá-lo, editá-lo e removê-lo conscientemente nessa seção. O contador considera somente as nove modalidades principais.

O endpoint family nunca é copiado para IPTV + P2P: são modalidades diferentes. Os testes históricos permanecem legíveis e o bloqueio de teste único por telefone continua. O login aprovado não sofreu alteração visual nesta versão.

## Segurança e escopo
Links permanecem criptografados e a listagem retorna somente status. Consulta e remoção exigem sessão administrativa e CSRF; consulta retorna mascarada e só é exibida ao clicar no olho. Configurado indica que o valor está salvo, não que a geração real foi validada. Salvar/carregar/remover não chama o fornecedor. Chaves próprias, volumes e credenciais existentes são preservados.

Este ajuste é do catálogo administrativo. Não altera automaticamente os menus do cliente nem muda o teste escolhido por um fluxo existente. A segmentação das modalidades adicionais no bot e a geração real no revendedor continuam como etapas próprias de validação.

## Verificação
49 testes Python aprovados, incluindo os nove endpoints principais e o anterior sem adultos, persistência/criptografia, consulta/remoção protegidas e isolamento dos valores. Navegador em computador e celular: nove cartões na ordem, salvar todos/individual, carregar, olho, remover, configuração anterior recolhida e preservação independente dos links; sem erros JavaScript/HTTP. Não houve chamada real ao fornecedor nem implantação no EasyPanel nesta revisão.
