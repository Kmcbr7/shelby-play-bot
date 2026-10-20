# Shelby Play Bot 2.2.11 — Campo reply e recusa de plano

## O que mudou

O retorno real informado pelo proprietário contém {"reply":"ID do plano inválido"}. Essa resposta é uma recusa do fornecedor, não um acesso e não se resolve alterando Texto/JSON.

- O leitor agora aceita um envelope JSON com campo reply textual, tanto no modo Texto quanto JSON, desde que a mensagem contenha usuário e senha reconhecidos pelos padrões configurados. O cliente recebe a mensagem interpretada, sem o JSON bruto.
- Respostas de erro não são convertidas em acesso. A recusa conhecida de ID do plano possui explicação específica no diagnóstico e em novas validações Master.
- A estrutura sem valores agora identifica o nome reply. Reanalisar uma captura antiga já salva mostra a nova explicação sem outra chamada.
- Análise de um corpo HTTP com status de erro não aparece como acesso reconhecido, mesmo se o texto tiver palavras semelhantes a credenciais.

## Como atualizar agora

Envie o ZIP completo somente à API no EasyPanel e implante mantendo Dockerfile.api, ENV, volume, ENCRYPTION_KEY e WORKER_TOKEN. WhatsApp e Telegram não precisam ser atualizados. Na instalação conjunta, preserve o Dockerfile da raiz utilizado anteriormente.

Depois abra Testes → Atualizar diagnóstico → Master #5 → Conferir retorno salvo → Reanalisar retorno salvo. Não é necessário gerar outro teste para conferir o erro já recebido.

## O que ainda depende do link / fornecedor

A chamada do Shelby usa a URL cadastrada na modalidade escolhida, sem acrescentar ou trocar ID de plano. Foi verificado com fornecedor simulado; não foi conferido diretamente o valor salvo no banco remoto.

O proprietário deve comparar privadamente o link salvo da modalidade com o link copiado pelo botão do fornecedor. Se forem diferentes, recadastrar somente o afetado. Se forem idênticos e a recusa persistir, o fornecedor precisa verificar o plano associado ou explicar os parâmetros exigidos pela chamada. Não inserir um ID inventado, alterar os tokens ou usar links de outras modalidades para contornar a recusa.

Os links privados das imagens não foram incorporados ao código/ZIP. A atualização não substitui os links do banco remoto, não altera modalidade e não muda método ou formato por conta própria.

A criação de acesso mostrada na validação #4 é separada da recusa da #5. O corpo da #4 não foi capturado retroativamente. O suporte a reply foi testado com mensagem de acesso sintética; ainda não prova qual será o corpo de sucesso real do fornecedor. Capturas existentes, histórico, regras de cliente e Master permanecem preservados. Não há repetição automática nem nova entrega ao reanalisar.

## Verificação

169 testes Python aprovados, incluindo reply válido em Texto/JSON, recusa de plano, erro HTTP sem falso sucesso, reanálise da captura salva e chamada única com o link selecionado preservado. Os 11 testes Node da base 2.2.10 já estavam aprovados e os workers não foram alterados nesta versão.

QA desktop/celular: explicação da recusa, consulta privada, ocultação, reanálise e exclusão de captura com histórico preservado; sem geração/envio e sem erros JavaScript ou largura excedente.

Nenhuma chamada ao fornecedor real, alteração no painel remoto, mensagem real, implantação ou construção Docker foi feita neste ambiente. A solução do ID inválido depende da conferência do link / plano no fornecedor; não é apresentada como concluída por esta atualização.
