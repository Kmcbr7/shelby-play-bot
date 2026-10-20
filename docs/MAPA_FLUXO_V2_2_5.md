# Mapa do fluxo atual — Shelby Play Bot 2.2.5

Este mapa descreve o código entregue. Não pressupõe configurações ou histórico da instalação remota.

## Recepção
Telegram: robô animado na abertura, conforme regra de sessão; WhatsApp: apenas texto e menu. Saudação na primeira linha, apresentação na segunda e pergunta separada. Menu principal: Conhecer, Planos e contratação, Ativar aplicativo, Renovar acesso e Suporte. Teste não aparece no menu principal.

## Conhecer
Apresentação do serviço → conteúdo → dispositivos compatíveis → grupo e horários de suporte. Única ação: Voltar ao menu.

## Planos e contratação
1. Escolher Start (1 dispositivo), Premium (1/2) ou Family (3/4).
2. Premium/Family: escolher quantidade de dispositivos.
3. Escolher período (30 dias, 3 meses, 6 meses ou 12 meses). Preço indisponível leva a cotação humana.
4. Resumo de plano, quantidade, período e valor.
5. Entendi, continuar.
6. Ações: Testar por 3 horas (apenas elegível), Contratar, Voltar aos planos e Menu principal.
7. Se teste estiver bloqueado, a mensagem explica a condição registrada: cliente atual/antigo, renovação, teste anterior ou conferência.

Entendi, continuar não deve criar pedido ou exibir Pix.

### Ramo Contratar
Contratar → coletar/completar dados necessários → mostrar os dados para confirmação/correção → Confirmar dados → criar/reutilizar pedido pendente do mesmo valor e serviço → exibir Pix → Enviar comprovante → conferência humana → registrar entrega do acesso.

Dados já cadastrados são reutilizados e apresentados para confirmação; não são perguntados novamente sem necessidade. Telegram usa identidade do canal e e-mail para cadastro; para testes exige o próprio contato verificado. WhatsApp usa nome, contato e e-mail conforme já disponíveis. Confirmar dados de um ramo antigo não deve criar cobrança enquanto o usuário está numa etapa diferente.

### Ramo Testar
1. Testar por 3 horas.
2. Confirmar identificação/telefone quando necessário.
3. Verificar um único teste por novo cliente. Cliente atual, antigo ou com teste anterior não prossegue.
4. Escolher Smart TV, celular, TV Box ou computador.
5. Smart TV: escolher Samsung, LG, TCL, Philips, AOC, Sony, Hisense ou Outra marca.
6. Já tenho aplicativo ou Preciso instalar.
7. Listar aplicativos cadastrados para a marca. TCL oferece MagicTV quando aplicável. Outro aplicativo/modelo não reconhecido solicita informação e encaminha à equipe.
8. Mostrar orientação, eventual avaliação/licença do aplicativo separada do serviço e link da loja quando cadastrado.
9. Continuar com o teste.
10. Completo com adultos ou Completo sem adultos.
11. Coletar/completar e confirmar dados necessários.
12. Chamada interna do endpoint escolhido, se geração estiver habilitada e link configurado.
13. Resposta reconhecida: enviar dados reais de acesso. Falha/retorno desconhecido: conferência humana sem nova geração automática.
14. Contratar meu plano, Preciso de ajuda e Menu principal.

Não há etapa extra de Confirmar modalidade entre a escolha e o cadastro/geração. O cadastro já fazia parte do fluxo aprovado.

Celular, TV Box e computador: o código atual encaminha instalação à equipe. O catálogo administrativo de nove links não publica por si só essas modalidades nem define compatibilidade por aparelho.

## Ativar aplicativo
Ver aplicativos / Já tenho aplicativo / Preciso de indicação → lista de apps pagos ativos com preço → selecionar app → informações de preço, validade, marcas e instruções → Solicitar ativação → cadastro/confirmar → Pix → conferência e ativação humana. Sem catálogo, encaminha atendimento. O teste do aplicativo é independente do serviço.

## Renovar acesso
Cliente identificado → plano, dispositivos, validade e situação → Renovar meu plano ou Solicitar troca de plano. Renovar: período → resumo → Entendi → Contratar → cadastro/confirmar → Pix. Troca de plano: resumo da solicitação → equipe, sem novo teste. Contato sem assinatura recebe orientação para contratar.

## Suporte
Problema com acesso → consultar validade cadastrada; vencido leva a renovar/contratar; validade desconhecida leva à conferência; válido pede problema por texto. IA opcional se habilitada/configurada, até duas orientações antes da equipe.

Ajuda com aplicativo, pagamento/pedido e atendimento humano seguem seus ramos atuais. O pedido de humano coleta resumo, abre solicitação, notifica e pausa o bot. O grupo de suporte aparece para clientes com link configurado.

## Reinício e proteção
Após aproximadamente 10 minutos de inatividade, a próxima interação volta à recepção e preserva histórico/cadastros. Pausa humana impede automações. Contatos e clientes permanecem separados no painel. Nenhum retorno ao menu, troca de plano, exclusão da lista ou mudança de canal libera outro teste para a mesma identidade verificada.
