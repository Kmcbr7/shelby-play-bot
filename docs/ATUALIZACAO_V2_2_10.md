# Shelby Play Bot 2.2.10 — Retorno privado do fornecedor

## Resultado e limite da correção

A criação de um teste no fornecedor foi demonstrada pelas imagens do proprietário, no horário da validação Master #4. O Shelby registrou que não reconheceu as credenciais. Isso justifica investigar o corpo HTTP recebido; a mensagem visual do painel do fornecedor não permite determinar esse corpo.

Esta versão registra o corpo de futuras respostas HTTP, de forma criptografada, e oferece análise administrativa sem repetir a geração. Ela não recupera a resposta antiga da Master #4: a versão anterior não a armazenava. Não afirma que o formato real do fornecedor já foi identificado ou que a entrega real ao chat foi corrigida.

## Atualização

1. Preserve uma cópia de segurança do volume.
2. No EasyPanel, envie o ZIP completo somente ao serviço API. Mantenha Dockerfile.api e implante. Na instalação conjunta, mantenha o Dockerfile da raiz usado anteriormente.
3. Preserve ENV, volume, ENCRYPTION_KEY e WORKER_TOKEN originais. Não há nova variável obrigatória, nem necessidade de atualizar WhatsApp ou Telegram.
4. Abra Testes e atualize o diagnóstico. Tentativas antigas mostram que não existe captura retroativa.
5. Depois de conferir os links das modalidades, faça UMA validação Master pelo bot. A última chamada POST criou um teste no fornecedor; mantenha a configuração correspondente a esse teste, sem alternar métodos às cegas. Não use cliente comum para essa conferência.
6. Se houver falha de leitura, abra Testes → Atualizar diagnóstico → registro dessa nova validação → Conferir retorno salvo.
7. Envie somente um print da área “Estrutura sem valores”, incluindo HTTP, tipo e formato detectado. Não mostre o conteúdo privado.

Uma nova validação é uma chamada real e pode gerar outro acesso. Não execute validações repetidas. A partir do corpo capturado, abrir e reanalisar o registro não chama o fornecedor.

## Funções disponíveis

| Ação | Efeito |
| --- | --- |
| Conferir retorno salvo | Analisa o corpo já recebido com o leitor e configurações atuais |
| Estrutura sem valores | Identifica objetos, listas e tipos JSON sem usuário, senha ou valores; nomes de campos desconhecidos são ocultados |
| Reanalisar retorno salvo | Repete apenas a interpretação local; não gera, entrega, libera cota ou modifica o teste |
| Mostrar retorno privado | Administrador autenticado revela o corpo recebido; pode conter dados sensíveis |
| Ocultar agora | Limpa o conteúdo privado da tela; também é limpo ao fechar e após 60 segundos |
| Excluir captura | Remove somente a cópia de diagnóstico, preservando histórico e política do teste |

A indicação “retorno reconhecido” na reanálise é uma simulação local. Não significa entrega ao cliente e não enfileira uma mensagem. O status de conferência da tentativa permanece intacto. Não há tentativa automática nem reenvio após alterar campos.

## Proteção e armazenamento

- Corpo criptografado usando a ENCRYPTION_KEY existente. Preservar essa chave é obrigatório para ler dados antigos.
- Conteúdo nunca é gravado em logs ou auditoria. Auditoria registra somente administrador, ação e ID.
- Rotas privadas exigem sessão administrativa; ações exigem CSRF. Leitura privada responde com Cache-Control: no-store.
- Não são guardados cookies, cabeçalhos de autenticação ou endereço da requisição. Somente status HTTP, categoria de Content-Type e tamanho acompanham o corpo.
- Links internos de geração presentes no corpo são omitidos. Demais dados do corpo só aparecem na visualização privada explícita.
- Até 100 capturas recentes, com janela de sete dias; limpeza feita ao capturar, abrir diagnóstico ou consultar capturas. Cada corpo é limitado a 100 KB; um corpo truncado não é considerado reconhecido pela análise.
- Falhas sem resposta HTTP não têm corpo para capturar. Cadastros/links salvos antes da atualização não são alterados.

Não compartilhe prints do corpo privado. O resumo estrutural foi feito para permitir diagnóstico sem revelar os valores. O corpo não é executado como HTML na interface.

## Leitor de respostas

Texto continua usando os padrões configurados. JSON bruto com palavras de usuário/senha não é mais confundido com mensagem de texto: é necessário selecionar o formato e os campos corretos. Isso evita entregar JSON sem tratamento ao cliente.

Campos JSON agora aceitam caminhos por ponto. Exemplo apenas ilustrativo: se a estrutura efetiva mostrar uma mensagem dentro de data, o campo de mensagem poderá ser data.message. Campos de usuário, senha e vencimento também podem usar caminhos como data.username ou data.expires_at, conforme evidência do retorno real. Não altere para esses exemplos sem conferir o corpo recebido.

A mensagem formatada, DNS, nomes técnicos dos aplicativos e URLs de acesso continuam preservados pelas correções da 2.2.9.

## Validação

161 testes Python e 11 testes Node aprovados. Incluem captura na mesma chamada sem repetição, criptografia, limitação de tamanho e retenção, autenticação/CSRF, ausência de segredos no resumo/auditoria, análise sem entrega, exclusão privada e leitura de campos JSON aninhados.

QA de navegador desktop/celular: abrir retorno, mostrar/ocultar, reanalisar com configuração alterada e excluir captura sem remover o histórico; sem geração/envio e sem erros JavaScript/largura excedente.

Foram usados somente exemplos e fornecedor simulados. Nenhum link real foi chamado neste ambiente. Sem implantação remota, envio real de mensagens ou construção de imagem Docker. A confirmação final da integração depende do retorno real após atualizar a API.
