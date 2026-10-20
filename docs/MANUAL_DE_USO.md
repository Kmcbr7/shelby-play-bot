# Manual de uso

## Primeira configuração

Entre no painel, em Configurações. Preencha chave Pix e nome exato do recebedor. Cadastre clientes antigos em Clientes, incluindo os vencidos. Marque "Já é ou já foi cliente". Isso preserva o bloqueio mesmo que não tenha uma assinatura atual.

Para importar uma base, use CSV com phone,name,plan,expires. Telefone: DDI+DDD+número, só dígitos. O arquivo docs/clientes-exemplo.csv é apenas um exemplo; não importe sem substituir seus dados.

```powershell
python -m app.manage import-clients --csv "clientes.csv"
```

Docker: copie o CSV para o container com docker compose cp clientes.csv api:/tmp/clientes.csv e execute docker compose exec api python -m app.manage import-clients --csv /tmp/clientes.csv.

Não há integração automática com o cadastro completo do painel fornecedor nesta versão. Se um cliente antigo não for importado, não há como identificá-lo só por ele responder "sou novo".

## Conexões

WhatsApp: inicie o worker e leia o QR em Conexões. Sessão persistente em volume próprio.
Telegram: configure o token no .env e inicie o worker. Conversas de grupos são ignoradas; o atendimento é privado.

No Telegram, o bot pede o contato próprio antes de teste, compra ou renovação. Contatos de terceiros ou números digitados não vinculam o cadastro. O mesmo telefone reconhecido no WhatsApp usa o mesmo histórico no Telegram. Pessoas com números diferentes ainda podem criar outro cadastro; não prometemos identificação absoluta de uma pessoa.

## Testes

Os quatro endpoints dos prints estão em app/private_seed.py e são gravados criptografados no banco ao inicializar. Nunca são chamados pelo init. Não publique o ZIP ou esse módulo: contêm configuração privada. A geração começa desabilitada.

Confira caracteres dos links copiados do seu painel em Configurações. Foram transcritos de imagens e não foram acessados. Você pode substituir cada URL sem expor o endereço ao cliente.

A mensagem de exemplo fornecida é de um plano pago de três meses. Ela não revela o tipo HTTP ou a estrutura JSON real do webhook. Configure método GET/POST, formato Texto/JSON e reconhecimento da resposta conforme a documentação do fornecedor. Para texto, um exemplo de padrão é Usuário:\s*\d+; com a mensagem completa normalizada, o parser remove asteriscos antes de validar. Confirme que o retorno também contém senha e dados necessários. Para JSON, configure os nomes dos campos de primeiro nível.

Ao habilitar, uma solicitação elegível reserva o teste no banco antes da chamada. Cliques simultâneos ou outra opção não geram um segundo. Timeout, erro ou formato não reconhecido ficam em conferência: o fornecedor pode ter gerado o acesso mesmo sem resposta. Confirme no fornecedor e atenda pelo suporte; não apague o histórico para tentar de novo.

O bot usa o vencimento retornado. Sem vencimento reconhecido, não agenda lembretes nem presume 3 horas. Com vencimento válido, envia confirmação de acesso após aproximadamente 5 minutos, lembrete nos últimos 15 minutos e mensagem ao encerrar. Contratação confirmada interrompe os lembretes de teste. Mensagens ficam na fila caso um canal esteja offline.

## Pix manual e entrega

1. Cliente escolhe serviço, dispositivos, duração e conteúdo adulto se Completo.
2. O pedido grava o preço daquela compra. Alterações futuras no catálogo não mudam esse pedido.
3. Bot apresenta chave Pix, nome do recebedor e valor.
4. Cliente envia imagem/PDF de até 5 MB ou texto com referência. Pedido vai para conferência.
5. Abra Pedidos e Pix. Veja o comprovante, confirme o dinheiro na conta e clique Aprovar Pix.
6. Ative/renove no seu painel fornecedor.
7. Clique Entregar acesso e informe dados reais e vencimento. O bot envia ao cliente e marca como cliente permanente.

O botão Aprovar Pix não renova no fornecedor nem entrega credenciais inventadas. Entregar acesso exige pagamento aprovado. Repetir a ação é bloqueado pelo estado do pedido.

## Suporte e atendimento humano

Tickets ficam em Atendimento. Assumir pausa respostas automáticas daquela conversa; outros clientes e o outro canal continuam funcionando. Responder envia sua mensagem ao cliente. Retomar devolve a conversa ao bot. Resolver fecha o ticket e retoma o bot. Mensagens adicionais recebidas durante a pausa são registradas como complementos.

O suporte desta versão usa orientações e coleta estruturada, sem IA generativa. Horário humano: seg–sex 08h–20h; sábado 09h–18h; domingo recebe resumo e orienta segunda-feira, sem prometer atendimento no descanso. Fuso America/Sao_Paulo.

## Aplicativos

Cadastre nome, preço final, validade, marcas/modelos confirmados e dados necessários à ativação. Nenhum app ou preço foi inventado. Indicações dependem de confirmação da equipe. Pedidos de ativação são tickets com valor informado; a equipe orienta cobrança e confirma a ativação manualmente. Ainda não há integração com o fornecedor de licenças de apps.

## Conversas e histórico

Após 10 minutos sem mensagem do cliente, o estado da conversa é reiniciado. A próxima mensagem abre o menu. Não há mensagem automática de encerramento. Clientes, testes, pedidos e tickets permanecem. Atendimento humano pausado não é retomado por esse timer.

## Limites operacionais

ListMenu usa WPPConnect/WhatsApp Web. A existência do método não garante entrega/renderização em toda versão. Se o envio for rejeitado, usa menu numerado. Rejeições silenciosas dependem de teste no celular e ajustes de versão. Sem login real, não foi validado em sua conta.

A fila tenta entregas no máximo cinco vezes. Falhas aparecem no indicador da visão geral; consulte os logs. Uma interrupção depois do envio e antes da confirmação pode repetir uma mensagem, mas não gera novo teste nem altera o pagamento novamente.

O botão de configuração de testes não acessa o fornecedor por si. Apenas uma solicitação elegível de cliente chama o endpoint.

## Central de conexões 1.2

Consulte `ATUALIZACAO_1_2.md` para os controles de QR Code, desconexão e configuração do Telegram pelo painel. O token é protegido e não precisa ser copiado para `.env` quando salvo pelo painel. A área de conexões atualiza automaticamente a cada 3 segundos.
