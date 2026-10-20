# Atualização 2.2.12 — seleção de contatos, clientes e pedidos

Em Clientes ou Contatos / interessados, marque cada cadastro ou use “Selecionar todos desta página”. A seleção vale apenas para os até 25 registros exibidos. Trocar de página, filtro, segmento ou atualizar a lista limpa a seleção.

Use “Excluir selecionados da lista”, confira os nomes na confirmação e confirme. Os cadastros saem da lista principal, mas continuam disponíveis em “Excluídos da lista”. Nesse filtro, é possível selecionar e restaurar vários cadastros.

A exclusão da lista preserva identidades, pedidos, testes e a marcação de cliente atual/antigo. Não libera um novo teste gratuito. As permissões de marketing dos selecionados são desativadas; restaurar não as reativa.

A aba Contatos / interessados reúne pessoas que interagiram com o bot ou fizeram teste sem contratação registrada, além de contatos manuais. Não é uma transcrição das conversas.

Esta versão altera somente a API e o painel servido por ela. Atualize o ZIP no serviço API do EasyPanel, mantendo o Dockerfile.api e os volumes, e implante. Telegram e WhatsApp não precisam de nova implantação por este ajuste. Atualize a página do navegador após a implantação.

A operação em lote exige sessão administrativa e CSRF. Rejeita seleções desatualizadas sem alteração parcial. Não foram feitas exclusões em produção nem chamadas reais ao fornecedor nesta revisão.

Validação local: 185 testes Python aprovados, sintaxe JavaScript e navegação real em navegador local, em desktop e celular: seleção individual, seleção da página, cancelamento, exclusão, restauração, filtros e ajuste automático da última página vazia. Nenhuma chamada real ao fornecedor.

## Pedidos

Pedidos cancelados ou entregues agora têm “Excluir da lista” individual e seleção em lote. Pedidos aguardando pagamento, em conferência ou pagos com entrega pendente continuam visíveis e não podem ser ocultados por esta limpeza. Cancelar continua sendo uma ação separada.

Use o filtro “Excluídos da lista” para restaurar pedidos. O status original, os comprovantes, o faturamento e o histórico do cliente são mantidos. A implantação adiciona automaticamente uma coluna de arquivamento ao banco existente; não é necessário limpar os dados.

## Atendimento

A área existente reúne chamados e solicitações de atendimento humano, em WhatsApp e Telegram. Não registra nem exibe a transcrição completa do atendimento automático antes/depois da venda. Uma central completa de conversas ainda não faz parte desta versão.
