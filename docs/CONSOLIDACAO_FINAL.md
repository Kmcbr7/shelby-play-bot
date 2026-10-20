# Shelby Play — consolidação V1.5 + ajustes V1.6

Base: V1.5 com atendimento, IA, notificações, onboarding, planos e instalação única/separada.

Alteração incorporada: submenu Ativar aplicativo com opções **Ver aplicativos disponíveis**, **Já tenho um aplicativo**, **Preciso de uma indicação**, **Menu principal**. As três entradas consultam em tempo real os aplicativos ativos de ativação paga cadastrados no painel. Exibem preço, validade e detalhes; **Solicitar ativação** utiliza o fluxo existente de cadastro/pagamento, sem liberar licença automaticamente.

O fluxo de teste mantém bloqueio por histórico (um teste no máximo, apenas para cliente novo) e troca de plano via atendimento humano. Teste entre canais exige identidade verificada pelo mesmo telefone.

## Atualização recomendada da instalação atual

**Mantenha os três serviços existentes**: não migre para o modo único sem plano explícito de sessões. Atualize API pelo `Dockerfile.api`, Telegram conforme configuração atual da API/worker e WhatsApp pelo `workers/whatsapp/Dockerfile`. Preserve variáveis de ambiente, comandos de inicialização, volumes e tokens existentes. Em EasyPanel, confira a localização e o contexto de build antes de implantar. Não aplique `Dockerfile` da raiz do modo único no serviço da API enquanto os workers antigos estiverem ativos: causaria dupla execução.

Backup de volume concluído não implica consistência transacional do SQLite se o serviço estava ativo; faça backup consistente do banco antes da implantação. Guarde backup externamente à VPS.

## Limitações

O pacote não foi implantado neste EasyPanel. Credenciais reais, APIs de teste, entrega Pix, e fluxo de WhatsApp real dependem de homologação na instalação. Configuração de volume e domínio não pode ser alterada automaticamente apenas pelo upload do ZIP no EasyPanel.
