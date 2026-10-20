# Atualização 1.1 — visual e carregamento de estilos

Login centralizado com formulário compacto, identidade Shelby Play, fundo azul profundo, violeta e dourado discreto. Autenticador em seção expansível. Layout adaptado para celular e computador.

Os arquivos visuais agora usam /static/shelby-play/ e versão na URL. Isso evita reutilizar CSS/JavaScript de outro projeto aberto anteriormente em localhost:8000. Arquivos estáticos exigem revalidação; páginas e dados continuam sem cache.

## Atualizar sua instalação Docker Desktop

1. Extraia o ZIP atualizado.
2. Copie o conteúdo de SHELBY_PLAY_PREMIUM para a pasta existente do projeto, substituindo os arquivos de código quando o Windows perguntar.
3. Abra PowerShell na pasta que contém docker-compose.yml.
4. Execute:

```powershell
docker compose up -d --build api
```

5. Abra http://localhost:8000/login e pressione Ctrl+F5.

Não execute setup_env ou init novamente para essa atualização. O ZIP não inclui .env, banco ou sessões. Mantenha esses arquivos e volumes da sua instalação existente.

## O que mudou

- Login reformulado, centralizado e com campos de largura limitada.
- Identidade visual consistente com o painel administrativo.
- Assets exclusivos da Shelby Play e tratamento de cache.
- Sem alteração nas regras de testes, Pix ou credenciais de acesso.

Se ainda aparecer sem formatação, abra http://localhost:8000/static/shelby-play/panel.css?v=1.1. Deve mostrar o arquivo CSS. Se aparecer erro, confirme que o build ocorreu na pasta atualizada e confira docker compose logs --tail=50 api.
