# Shelby Play 2.1.1

## Instalar sem perder dados
Faça backup do volume e do ambiente do serviço no EasyPanel. Substitua o código pelo conteúdo deste ZIP e implante novamente usando o Dockerfile da raiz. Preserve ENV, ENCRYPTION_KEY, banco, sessões e volumes existentes. Não crie um volume vazio nem altere a chave de criptografia. Atualize a página com Ctrl+F5 depois da implantação. A instalação completa e os serviços continuam conforme README e docs/ATUALIZACAO_V2_1.md.

## Menu lateral
Rolagem independente pela altura disponível, em computador e celular. Posicione o cursor sobre o menu para rolar até Configurações, Auditoria e Sair. O menu não depende da rolagem do conteúdo central.

## Clientes e contatos
Em Clientes há duas abas:
- Clientes: somente cadastros com contratação registrada, inclusive clientes antigos/vencidos.
- Contatos / interessados: pessoas que conversaram ou fizeram teste sem contratação registrada.

A classificação usa o indicador já existente de cliente atual ou antigo. Não apaga nem duplica cadastros. Nenhuma migração por nome, telefone ou presença de plano é presumida. A lista e os clientes recentes da visão geral passam a considerar apenas clientes. Contatos podem ser filtrados por presença ou ausência de teste. Os excluídos da lista são filtrados separadamente em cada aba.

A entrega de um pedido de plano pelo fluxo existente registra a contratação e move o cadastro para Clientes. Para um cliente contratado fora do sistema, edite o cadastro existente e marque Já é ou já foi cliente. Não basta conversar, ter um pedido pendente ou fazer teste grátis. Não cadastre novamente o mesmo número. A condição de antigo cliente não pode ser apagada para liberar outro teste.

Novo contato inicia com a opção de cliente desmarcada. Histórico, pedidos, vínculos dos canais e bloqueio de teste único são preservados. Excluir da lista não apaga histórico nem libera teste novo; restaurar também não concede autorização de marketing.

## Geração no painel de revenda
A seção Integrações possui atalho para Testes → Links internos de geração. Cadastre os links do fornecedor e salve. Configure o formato real da resposta em Configurações → Fornecedor. Antes de habilitar geração, cadastre os clientes antigos para manter os bloqueios corretos.

As chaves da seção Integração externa experimental pertencem ao Shelby Play. Elas não substituem os links do fornecedor, não habilitam geração e não são uma integração já validada com o revendedor. Não é necessário gerá-las para o fluxo de testes por links internos.

Este pacote não faz chamadas ao fornecedor durante atualização ou configuração. A geração será validada na etapa de integração com suas contas, pelo fluxo autorizado de novo cliente, sem expor links no chat. A resposta do fornecedor precisa ser reconhecida antes de entregar os dados; resposta desconhecida segue para conferência para evitar duplicação.

## Verificação desta atualização
47 testes Python aprovados, incluindo separação, paginação, filtros, restauração, histórico de testes e manutenção do bloqueio de antigo cliente. Revisão no navegador em 1280×670, 1024×600 e 390×650: rolagem até Auditoria, abas, cadastro e ficha de contato, sem erros JavaScript/HTTP. Não foi feita chamada real ao revendedor, envio externo nem implantação no EasyPanel nesta etapa.
