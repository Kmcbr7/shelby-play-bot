# Shelby Play V1.7.7 — visual real e rodapé

- Base: V1.7.6 preservada, incluindo integração opcional e gerenciamento de chaves.
- Painel administrativo: hero, cards com dados reais, tabela de clientes, ações rápidas, resumo financeiro e canais.
- Nunca apresenta números fictícios; os contadores vêm das rotas existentes da API.
- Rodapé: © 2026 SHELBY PLAY. Todos os direitos reservados.
- Cache dos arquivos CSS/JS atualizado para `1.7.7`.
- Os demais módulos, API e workers não foram modificados.

## Atualização EasyPanel

Faça backup atualizado do volume da API. Atualize somente `shelby-play-api` usando `Dockerfile.api`, mantendo os volumes, segredos e variáveis atuais. Valide logs, login, navegação, configurações e dados reais antes de considerar a implantação pronta. Não substitua os workers do Telegram e WhatsApp para esta atualização visual.

## Limitações

Este pacote não comprova compatibilidade da App Key/Auth Key com o fornecedor e não ativa geração de teste por terceiros.
