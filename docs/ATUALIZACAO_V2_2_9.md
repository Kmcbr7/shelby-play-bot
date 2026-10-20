# Shelby Play Bot 2.2.9 — Diagnóstico da geração e leitura do acesso

## O que foi identificado

As imagens mostram que o Master foi reconhecido e que a API informou “requisição não enviada”. A tentativa parou antes do envio HTTP. Os dados de acesso ainda não tinham sido lidos nessa tentativa. O motivo exato no servidor remoto não pode ser deduzido das imagens antigas, pois o código anterior agrupava diferentes falhas locais sob a mesma mensagem.

“Configurado” confirma a existência de um valor salvo. Não confirma que a chave atual consegue descriptografá-lo, nem que método, formato e cliente HTTP estão válidos. O cadastro de App/Auth aceito no painel de revenda é separado: as chaves próprias não são enviadas pelo gerador que chama os links privados.

## Atualização no EasyPanel

1. Faça uma cópia de segurança do volume antes da atualização.
2. Envie este ZIP completo ao serviço API já existente. Mantenha Dockerfile.api e implante.
3. Preserve ENV, volume, ENCRYPTION_KEY e WORKER_TOKEN originais. Não apague banco, links ou históricos. Não há nova variável obrigatória.
4. Não é necessário atualizar os serviços WhatsApp e Telegram nesta versão. Na instalação conjunta, use o Dockerfile da raiz que já utiliza.
5. Abra Testes. No início da página aparece “Geração de testes, etapa por etapa”. Use Atualizar diagnóstico se necessário. Essa verificação NÃO aciona os links, NÃO cria testes nem envia mensagens ao fornecedor.

Se precisar de ajuda, envie somente o resultado do diagnóstico ou o primeiro erro exibido, sem mostrar URLs, chaves ou credenciais.

## Mapeamento completo

| Etapa | Responsável | Verificação / resultado |
| --- | --- | --- |
| Receber a escolha | Worker WhatsApp ou Telegram | Canal e identidade verificada chegam à API autenticada pelo worker |
| Identificar a permissão | API / Master | Contato autorizado recebe validação Master; cliente comum mantém política de um teste |
| Selecionar modalidade | Fluxo compartilhado | Dispositivo, aplicativo e modalidade apontam para o link cadastrado correspondente |
| Ler link privado | API / criptografia | Valor salvo é lido com a ENCRYPTION_KEY existente e endereço é validado |
| Preparar solicitação | API / fornecedor | Método GET/POST, formato, expressões de reconhecimento e inicialização HTTP |
| Chamar fornecedor | API / HTTP | Só após solicitação explícita pelo bot; timeout de 30 segundos, sem seguir redirecionamentos |
| Interpretar retorno | API / leitor de resposta | Reconhece usuário/senha, vencimento e preserva instruções, DNS e aplicativos |
| Registrar e responder | API / fila / worker | Guarda resposta criptografada e encaminha ao chat, respeitando pausa humana |

O diagnóstico local cobre leitura do link, configuração e inicialização HTTP. Não testa disponibilidade externa, autorização do fornecedor nem o conteúdo real da resposta. As duas últimas etapas aparecem pelo histórico de solicitações reais. Uma modalidade localmente pronta ainda precisa da validação real feita pelo proprietário.

## Como agir diante do diagnóstico

- Link ausente: cadastrar a modalidade correta.
- Link salvo ilegível: preservar a chave; restaurar a ENCRYPTION_KEY original ou recadastrar somente o link afetado. Não gerar uma nova chave para corrigir dados antigos.
- Endereço incompatível: recopiar o link de geração HTTPS do fornecedor sem texto ou espaços no meio.
- Método, formato ou padrão inválido: ajustar em Configurações → Fornecedor conforme o retorno efetivo do fornecedor.
- TLS, proxy ou dependência local: conferir o ambiente da API e a imagem implantada. Não compartilhar valores dessas variáveis em prints.
- Falha antes do envio: status “não gerado”, direito de teste preservado para cliente comum.
- Falha após iniciar a chamada: sem confirmação, exige conferência no fornecedor antes de repetir. Uma falha de conexão não comprova ausência de geração.

Nenhum registro de cliente é apagado ou liberado automaticamente para repetir testes. O Master mantém validações próprias sem limite de quantidade e proteção contra cliques simultâneos.

## Formato de acesso informado pelo proprietário

O leitor foi validado com um exemplo sintético que reproduz a mensagem: usuário, senha, plano, criação, vencimento, conexões, DNS SMARTERS, DNS XCIPTV / BLINK / OUTROS, links de aplicativos e códigos de instalação. Credenciais reais do exemplo não foram incluídas no pacote.

- Texto com asteriscos e quebras HTML é normalizado para o chat.
- JSON com campos configurados de usuário e senha continua aceito. JSON cujo campo de mensagem configurado contém o texto completo também é interpretado.
- A substituição de marca não modifica URLs nem o nome técnico XCIPTV.
- Vencimento sem expressão configurada não provoca erro de captura.
- Servidores e links necessários ao acesso são preservados; links internos de geração não devem ser expostos ao cliente.

Para resposta em Texto, os padrões usuais são:

```text
Sucesso: Usuário:\s*\S+
Vencimento: Vencimento:\s*([^\n]+)
Formato da data: %d/%m/%Y %H:%M:%S
```

O texto visual fornecido não determina se o HTTP retorna Texto ou JSON; mantenha o formato correspondente ao fornecedor. O exemplo cita plano de três meses: o sistema preserva o plano e vencimento realmente retornados, sem convertê-los artificialmente em três horas. Confirme que cada link corresponde à modalidade desejada.

## Verificação desta entrega

155 testes Python e 11 testes Node aprovados. Incluem diagnóstico sem requisição externa, configuração inválida, chave incompatível, falha de inicialização HTTP, histórico sem segredos, preservação do direito ao teste antes do envio, texto completo de acesso, JSON com mensagem e preservação de DNS/URLs.

QA no navegador em desktop e celular: diagnóstico, contagem de links legíveis, erro de link ilegível e atualização; sem erros JavaScript ou largura excedente. Abrir e atualizar o diagnóstico não criou tentativas nem mensagens na fila.

Não foram feitas chamadas reais ao fornecedor, mensagens reais, acesso ao banco remoto, implantação ou construção de imagem Docker neste ambiente. A causa exata da falha remota será identificada pelo novo diagnóstico no servidor do proprietário. Login, marca e workers foram preservados.
