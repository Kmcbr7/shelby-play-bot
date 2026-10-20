# Shelby Play V1.7.8 — acabamento visual

- Visual da Central atualizado para azul elétrico, grafite-marinho e ouro.
- Banner com camadas de energia feitas em CSS, mantendo a logo PNG e sem imagem estática do dashboard.
- Cabeçalho com acesso à pesquisa de clientes (Ctrl+K).
- Resumo gráfico de valores de pedidos pagos dos últimos 30 dias, calculados a partir dos dados reais.
- Menu lateral com atendimento e rodapé preservado.
- API, regras de testes, permissões, persistência, Telegram e WhatsApp: não alterados.
- O gráfico não inventa vendas; na ausência de pedidos pagos, aparece sem barras significativas.
- Para EasyPanel: atualizar somente shelby-play-api usando Dockerfile.api, preservando volumes e environment. Fazer backup antes.
