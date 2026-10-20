# Shelby Play V1.8.2 — aplicação visual da referência aprovada

Base: V1.8.1. Arquivos de backend, banco, sessões e workers preservados.

## Alterações
- Marca na barra lateral extraída da referência aprovada: `app/static/shelby-play/brand-approved.webp`.
- Composição do banner extraída da referência aprovada: `app/static/shelby-play/hero-approved.webp`. O HTML do hero segue presente como fallback responsivo e para tecnologias assistivas.
- Regras CSS específicas de desktop aplicam esses elementos na página inicial. No mobile utiliza-se o layout CSS responsivo anterior.
- Ícones de WhatsApp e Telegram nas informações dos canais (`app/static/shelby-play/whatsapp.svg`, `telegram.svg`).
- Cache busting atualizado na página de administração.

## Restrições
- Os dados dos cartões, tabela e gráficos são obtidos da API existente e não da imagem ilustrativa.
- Não houve mudança de endpoints, credenciais, fluxos dos bots ou volume.
- Nenhum teste de integração de fornecedor foi realizado.

## Instalação EasyPanel
1. Execute um backup do volume da API.
2. Na fonte de `shelby-play-api`, envie o ZIP, mantendo `Dockerfile.api`.
3. Não substitua variáveis de ambiente e nem remova `/app/data`.
4. Implante apenas a API para verificar o layout. Atualize o navegador com Ctrl+F5.
5. Verifique dashboard e demais páginas; mantenha os outros dois serviços como estão.
