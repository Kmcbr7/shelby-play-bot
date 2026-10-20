# Shelby Play V1.8.3 — ajustes visuais

- Logo lateral centralizada, altura limitada a 144 px para não sobrepor a navegação.
- Nova entrada Integrações no menu que abre a seção experimental já existente em Configurações. Não foi criada nova API nem modificada a lógica de geração de testes.
- Login atualizado para identidade azul-marinho e azul elétrico, utilizando a marca aprovada. Os campos e a autenticação existentes foram preservados.
- Banner aprovado da V1.8.2 preservado.
- Rodapé legal no login e painel.

## EasyPanel
Faça backup atualizado da API, preservando `/app/data` e as variáveis de ambiente. Atualize apenas `shelby-play-api` com `Dockerfile.api`. Não remova ou recrie volumes; não precisa atualizar os workers.

## Limites
Visual final deve ser conferido no navegador em diferentes larguras. A integração experimental não passou a gerar testes automaticamente.
