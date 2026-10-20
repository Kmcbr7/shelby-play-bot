# Shelby Play — Integração com painel fornecedor (experimental)

## Situação atual

**Não está operacional.** A configuração opcional `external_bridge_enabled` inicia desativada (`false`). A opção no painel é **apenas uma sinalização de preparo** e não autoriza nem dispara requisições. Ativá-la não modifica o caminho existente de geração. Não há criação de chaves compatíveis com BotBot.

O código anterior do Shelby Play já possui um conector de links HTTPS `prpainel.online/api/chatbot/...` em `app/provider.py`. Seu método de chamada (GET/POST) e seu formato de resposta precisam coincidir com os do fornecedor. Se a resposta não contém dados de acesso reconhecidos, o código encaminha o teste para **conferência**, porque uma chamada pode ter gerado acesso mesmo após erro de rede. Não repetir automaticamente.

## O que o print do fornecedor comprova

1. O painel permite configuração por BotBot (App Key e Auth Key fornecidas pelo BotBot), ou por aplicativos Android de autores terceiros.
2. A tela mostra URLs para uso com aplicativos de resposta automática.
3. **Não comprova** que o painel aceite Apps/Auth Keys emitidas pelo Shelby Play; tampouco que URLs isoladas sejam uma API pública, estável ou autorizada para o servidor.

## O que seria necessário para integrar de verdade

- Autorização do fornecedor para usar os endpoints com automação externa.
- Especificação oficial de método, parâmetros, autenticação, limites e exemplos de resposta/erro, sem divulgar segredos.
- Ambiente de teste do fornecedor, com teste que não consuma cota real.
- Mapeamento entre botões de teste e ofertas fornecidas; confirmação explícita do prazo de 3 horas.
- Tratamento idempotente ou consulta de status para evitar dois acessos quando a rede falhar.
- Verificação do histórico por cliente novo e telefone verificado; usuários já atendidos, vencidos e testados devem ser bloqueados.
- Credenciais guardadas no backend (não em JavaScript público); permitir rotação e registro de auditoria sem salvar senhas em logs.

## Como testar quando obtivermos documentação

1. Fazer backup verificado dos volumes no EasyPanel. Manter API, Telegram e WhatsApp separados.
2. Deixar `external_bridge_enabled=false` e `trials_enabled=false` enquanto testamos somente código e formatos de respostas fictícias.
3. Pedir ao fornecedor um endpoint **sandbox** ou oficial, documentado; nunca experimentar em massa nos links de produção.
4. Testar respostas fictícias: sucesso, falha, timeout após sucesso, duplicidade e expirado.
5. Ativar apenas após testes completos com autorização e monitoramento. Em caso de incerteza, manter solicitação em revisão humana.

## Como desligar / reverter

Em Central > Configurações, desmarcar **Habilitar sinalização do módulo experimental** e salvar. Isso não modifica os links atuais nem o histórico de testes. Para impedir gerações externas, também desmarcar **Habilitar geração automática**. A opção experimental por si só não liga integração alguma.

## Limitações relevantes

WhatsApp e Telegram exigem tratamento de identificadores diferentes. Um ID Telegram não revela telefone; para prevenção de duplicidade entre contas, usar telefone obtido com consentimento. Não prometer teste gerado quando o fornecedor não confirmou. BotBot e Apps de Android podem ter processos contratuais próprios.
