# Atualização 2.1.2

Consulte `ATUALIZACAO_V2_1_2.md` para o comportamento atual, formato, mascaramento, revogação e limites. O texto abaixo registra a introdução do módulo. A localização atual é **Integrações → Integração externa experimental**. Continua sem endpoint público que consuma essas chaves.

# Chaves próprias — módulo experimental V1.7.6

## Onde encontrar
No painel administrativo, abra **Configurações → Integração externa experimental**.

- **Gerar chaves:** cria uma App Key e uma Auth Key próprias. Só funciona se ainda não existirem.
- **Exibir chaves:** mostra novamente as mesmas chaves guardadas, mediante confirmação. Utilize apenas em ambiente privado.
- **Substituir chaves:** exige confirmação explícita; invalida as anteriores para quaisquer integrações próprias que venham a ser implementadas.
- **Ativar módulo experimental:** salva a preferência; **não cria testes, não dispara requisições e não habilita API de fornecedor**.

As chaves são criadas com geração aleatória criptograficamente segura e armazenadas criptografadas na tabela `settings` do banco existente em `/app/data`. Nunca são gravadas em documentação ou no ZIP. Para recuperá-las em implantação posterior, **preserve o volume da API e a variável `ENCRYPTION_KEY`**. Se trocar a chave de criptografia sem migrar os dados, o sistema não conseguirá ler os valores antigos.

## Limitação de compatibilidade
Essas chaves são **credenciais próprias da aplicação Shelby Play**, não são emitidas pelo BotBot nem pelo painel de revenda. Não há qualquer garantia de que `prpainel.online` as aceite. Só um fornecedor que suporte autenticação de aplicações externas pode validá-las. Não simule identidade de um fornecedor ou tente contornar a autenticação.

## Como validar sem riscos
1. Faça backup atualizado do banco/volume da API.
2. Gere chaves dentro de uma sessão administrativa privada.
3. Não publique chaves em prints, chats nem logs.
4. Verifique a documentação oficial do fornecedor, especialmente emissão e validação de credenciais.
5. Teste primeiro a compatibilidade sem disparar geração de teste real.
6. Mantenha `trials_enabled` desligado durante a investigação.

## Implantação
Preserve `Dockerfile.api`, `Dockerfile.telegram`, `workers/whatsapp/Dockerfile`, as variáveis de ambiente e os volumes atuais. Por enquanto só a API precisa da interface e dos endpoints novos. Todos os endpoints administrativos exigem sessão e proteção CSRF já existentes. Não existe endpoint de consumo autenticado por essas chaves nesta versão.
