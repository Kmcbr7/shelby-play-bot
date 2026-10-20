# V1.7.2 — Identificação automática no Telegram

- A API cria/vincula o registro do cliente ao ID estável do chat privado, com nome fornecido pelo Telegram.
- O bot encaminha também o nome de usuário público, quando disponível; o painel pode usá-lo como referência interna.
- Nos fluxos de planos e de aplicativos o bot não exige compartilhamento do contato para reconhecer o usuário.
- Para emissão de teste gratuito, se o usuário ainda não possui telefone **verificado**, o bot solicita compartilhamento de contato próprio. Isso é uma limitação de privacidade do Telegram e é necessário para dificultar a repetição de testes entre contas.
- O texto digitado com um número não é prova de titularidade do telefone. O backend só aceita como verificado o compartilhamento de contato que o worker verificou pertencer ao mesmo usuário.
- Se já existir um cadastro com telefone verificado, o vínculo só ocorre sem histórico conflitante; cadastros ambíguos são encaminhados para conferência.
- Na contratação pelo Telegram, o nome é reconhecido automaticamente e não se solicita telefone que o Telegram não compartilha; o e-mail de contato ainda pode ser solicitado.

## Atualização EasyPanel com três serviços existentes

1. **Não** remova os volumes existentes e mantenha as variáveis de ambiente.
2. Faça upload deste ZIP no serviço `shelby-play-api`, configurado com `Dockerfile.api`, e implante. Verifique registros e painel.
3. Faça upload deste mesmo ZIP no serviço `Shelby-Play-Telegram`, configurado com `Dockerfile.telegram`, e implante. Verifique os registros, `/start`, aplicativos e a identificação em contratação.
4. O worker de WhatsApp não precisa ser alterado para esta correção de identificação do Telegram. Não faça redeploy dele por causa deste ajuste.
5. Se possível, preserve uma cópia de backup da versão anterior fora da VPS antes de atualizar.

## Validação

A verificação local de fluxos específicos passou. A suíte completa não pôde ser executada neste ambiente sem a dependência de testes `pyotp`. A integração e os serviços de produção devem ser homologados no EasyPanel antes de liberar para clientes.
