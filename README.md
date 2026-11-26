## Atualização 2.5.4 — Horário da equipe, recado fora do horário e Área do Cliente no chat

Horário da equipe humana configurável em Configurações → Suporte e IA (padrão: seg–sex 09h–18h, sábado 09h–15h, domingo fechado). Fora do horário o bot avisa que a equipe está offline, diz quando volta e pede um recado, que chega no aviso marcado "Fora do horário". Pedido de atendente com apresentação do Shelby e sem encaminhar só por insistência (2 tentativas reais da IA antes). IA também para dúvidas gerais, com botões sugeridos. Menu novo com 👤 Área do Cliente (plano, reenviar acessos, renovar, pagamentos) e 📲 Apps premium; teste grátis só com apps gratuitos. Novos comandos Master: #cliente, #buscar, #vencendo, #vencidos, #bloquear, #desbloquear, #msg, #pedidos, #aprovar, #recusar, #resumo. Correções: canais (@newsletter) ignorados e mídia nunca vira texto base64. Veja [o guia da versão](docs/ATUALIZACAO_V2_5_4.md). Atualize a API e o worker do WhatsApp, preservando os volumes.

## Atualização 2.5.3 — Assistente IA Shelby

A IA responde primeiro em qualquer pedido de ajuda (planos, preços, Pix, instalação, aparelhos, renovação, texto livre e pedido de atendente), usando os dados reais do sistema e a nova Base de conhecimento. Encaminha à equipe só quando não resolve, quando o cliente insiste, no limite de rodadas ou em pagamento/troca de plano. Avisos de atendimento também no WhatsApp dos Contatos Master e no número do bot, comando `#assumir N`, IA opcional durante a espera e provedor configurável (Gemini grátis, OpenAI ou Groq). Veja [o guia da versão](docs/ATUALIZACAO_V2_5_3.md). Atualize somente o serviço API, preservando os volumes.

## Atualização 2.2.12 — contatos e pedidos em lote

Selecione cadastros individualmente ou todos os até 25 exibidos na página. Exclua da lista com confirmação e restaure pelo filtro “Excluídos da lista”. Pedidos cancelados e entregues também podem ser excluídos da lista individualmente ou em lote, com restauração. Histórico, faturamento e regra de teste único permanecem preservados. Veja [o guia da versão](docs/ATUALIZACAO_V2_2_12.md). Atualize somente o serviço API, preservando os volumes.

# Shelby Systems Premium 2.2.11

**Atualização 2.2.11:** suporte ao campo `reply` com mensagem de acesso validada e diagnóstico específico para recusa de ID do plano. Leia `docs/ATUALIZACAO_V2_2_11.md`. Atualize somente a API e reanalise a captura salva, sem outra geração. A recusa de plano ainda depende de conferir o link/fornecedor.

**Histórico 2.2.10:** captura criptografada do retorno HTTP, análise da estrutura sem valores, consulta privada e reanálise sem nova geração. Leia `docs/ATUALIZACAO_V2_2_10.md`. Atualize somente a API, preservando ENV e volumes. Capturas não são retroativas.

**Histórico 2.2.9:** diagnóstico local da geração em Testes, motivos específicos antes do envio e leitura do texto de acesso com DNS/URLs preservados. Leia `docs/ATUALIZACAO_V2_2_9.md`. Na instalação existente com três serviços, atualize somente a API, preservando ENV e volumes. O diagnóstico não chama links nem gera testes.

**Histórico 2.2.8:** contatos Master com validações sem limite de quantidade e histórico separado; perfil superior com nome/e-mail, cadastro de contatos Master e troca de senha. Leia `docs/ATUALIZACAO_V2_2_8.md`. Atualize somente a API na instalação existente com três serviços. Depois cadastre seus contatos em Perfil → Contatos Master e envie /master ao bot.

**Histórico 2.2.7:** Experimentar direto no menu principal, sem exigir plano. Tentativa sem confirmação não é apresentada como acesso recebido; conferência de não geração e arquivamento com histórico preservado. Leia `docs/ATUALIZACAO_V2_2_7.md` e `docs/MAPA_FLUXO_V2_2_7.md`. Atualize somente a API na instalação atual com três serviços.

**Histórico 2.2.6:** fluxo simplificado, modalidades do painel conectadas aos quatro dispositivos e celular segmentado em P2Power, PixelP2 e TV + P2P. Ativação de app com identificação no pedido. Leia `docs/ATUALIZACAO_V2_2_6.md` e `docs/MAPA_FLUXO_V2_2_6.md`. Na instalação existente com três serviços, atualize somente a API, preservando ENV e volumes.

**Histórico 2.2.5:** sequência de escolhas protegida contra botões antigos; motivo explícito quando o teste está bloqueado; cadastro sem destino implícito de cobrança. Leia `docs/ATUALIZACAO_V2_2_5.md` e `docs/MAPA_FLUXO_V2_2_5.md`.

**Histórico 2.2.4:** WhatsApp com texto/menu sem animação; Telegram animado preservado. Orientações para encontrar a geração automática de teste em `docs/ATUALIZACAO_V2_2_4.md`.

**Histórico 2.2.3:** recepção em linhas separadas e diagnóstico de envio da animação no Telegram. Leia `docs/ATUALIZACAO_V2_2_3.md`.

**Histórico 2.2.2:** robô animado na abertura do atendimento, antes do menu com emojis; sem repetição ao voltar durante o mesmo atendimento. Leia `docs/ATUALIZACAO_V2_2_2.md`, especialmente a atualização dos três serviços.

**Histórico 2.2.1:** catálogo com as nove modalidades solicitadas, mesmo modelo de cartões e login aprovado; link anterior sem adultos preservado separadamente. Leia `docs/ATUALIZACAO_V2_2_1.md`.

**Histórico 2.2.0:** identidade e login aprovados, catálogo privado de sete modalidades com links individuais, consulta mascarada, remoção e histórico preservado. Leia `docs/ATUALIZACAO_V2_2_0.md`.

**Histórico 2.1.3:** ícone de olho por chave e operações de chaves sem limite por administrador autenticado. Leia `docs/ATUALIZACAO_V2_1_3.md`.

**Histórico 2.1.2:** credenciais próprias sem prefixo, mascaramento, cópia, limpeza da tela, limite por administrador e revogação. Leia `docs/ATUALIZACAO_V2_1_2.md`.

**Atualização 2.1.1:** menu lateral com rolagem independente, Clientes separados de Contatos / interessados e atalho correto para configurar testes no fornecedor. Leia `docs/ATUALIZACAO_V2_1_1.md`.

Painel, WhatsApp e Telegram no mesmo pacote. A lógica comercial é compartilhada: WhatsApp usa ListMenu com alternativa numerada quando a biblioteca não consegue enviar a lista; Telegram usa botões.

## Atualizar uma instalação existente

Leia **docs/ATUALIZACAO_V2_1.md** antes de substituir os arquivos. Esta versão implementa contas adicionais por serviço, grupos autorizados, campanhas reais com agendamento/intervalo/limites, relatórios e controle de Atendimento e Marketing. Também amplia a gestão de clientes e testes. Preserve seu ambiente e volume. Não há campanha ativa após instalar; envios começam apenas quando você confirma um agendamento.

## Comece aqui no EasyPanel

Use **docs/INSTALACAO_UNICA_EASYPANEL.md**. A instalação recomendada usa um serviço App, Dockerfile da raiz e um volume. Ele inicia API, WhatsApp e Telegram, sem criar dois serviços de workers nem preencher comandos separados.

O Dockerfile não cria recursos no EasyPanel por conta própria. O arquivo **easypanel-template.json** prepara o serviço, ambiente, domínio e volume; depois envie o ZIP do código, escolha Dockerfile e implante. Se a versão do painel não aceitar o template, há o passo a passo equivalente no guia.

Em uma atualização, preserve o volume e as mesmas chaves. Não deixe workers antigos e novos conectados simultaneamente. Não apague volumes para atualizar.

## Docker Desktop

1. Extraia esta pasta.
2. Copie `.env.example` para `.env`.
3. Preencha `ADMIN_EMAIL` e `ADMIN_PASSWORD` (mínimo de 12 caracteres).
4. No terminal dentro da pasta, execute:

```powershell
docker compose up -d --build
```

Abra http://localhost:8000. Para parar sem apagar os dados:

```powershell
docker compose down
```

Banco, comprovantes, chaves, WhatsApp e Telegram ficam no volume `shelby_data`. Não utilize `down -v` para atualizações. Para uma instalação existente, informe WORKER_TOKEN e ENCRYPTION_KEY originais.

## Configuração pelo painel

- **Planos:** Start (1), Premium (1–2), Family (3–4). Start de 30 dias nasce com R$ 35,00. Preços antigos de planos Completo são preservados; novos períodos e quantidades sem preço ficam indisponíveis para compra até definir valor e habilitar.
- **Testes:** mantenha os nove links privados nas respectivas modalidades; o link anterior sem adultos permanece separado. Os valores ficam mascarados, com consulta administrativa autenticada. Em Configurações habilite os testes e ajuste o reconhecimento da resposta se seu fornecedor usa JSON ou outro formato. Nada é gerado ao salvar.
- **Aplicativos:** nome, preço, validade, marcas compatíveis, instruções, link da loja, licença gratuita/paga e dias de avaliação. Use marcas/sistemas separados por vírgulas (Samsung, LG, Android, iOS, Android TV, Fire TV, Windows, macOS, Linux). As caixas de seleção permitem restringir modalidades de teste por app. Sem seleção, vale o catálogo permitido para o dispositivo. A lista é usada nos dois bots. Uma marca vazia significa opção genérica, cuja compatibilidade deve ser confirmada pela equipe.
- **Configurações:** Pix (chave, favorecido, banco), grupo de suporte, ID Telegram para alertas, link exato do MagicTV Player, IA opcional e seus limites.
- **Conexões:** cadastre o token Telegram, conecte o bot e gere/escaneie o QR do WhatsApp. Conectar contas é necessário na primeira instalação.
- **Atendimento:** assumir/pausar, responder, resolver e retomar o bot. Você também pode atender diretamente pelo WhatsApp vinculado; quando terminar, retome pelo painel.

### Alertas

Abra o bot Telegram com sua própria conta e envie `/me`. Cadastre o ID retornado em Configurações. Com o Telegram conectado e seu atendimento ativo, receberá alertas de comprovante recebido, pagamento aprovado manualmente e encaminhamento humano. Os pedidos e atendimentos também aparecem no painel. Um comprovante nunca confirma recebimento bancário automaticamente.

### Fluxo novo

Conhecer a Shelby Systems → apresentação, conteúdo, dispositivos e horários → somente Menu principal.

Planos → Start/Premium/Family → dispositivos (quando necessário) → período → resumo → Entendi, continuar → Contratar; novo cliente elegível também vê Testar por 3 horas.

Contratar → nome → telefone de contato → e-mail → confirmar dados → Pix → enviar comprovante → conferência e entrega manual no painel.

Teste → identificar telefone verificado → Smart TV/Celular/TV Box/Computador. Smart TV → marca → Já tenho aplicativo/Preciso instalar → app e orientações → Continuar → Completo com/sem adultos → cadastro → chamada interna → resposta com acesso. Os caminhos Celular, TV Box e Computador encaminham à equipe por enquanto, pois a segmentação deles ainda não foi definida.

TCL inclui MagicTV Player para TVs com Google Play. Cole o link correto no painel; nenhum link de aplicativo foi inventado. Sem loja/precisa de ajuda → humano. Samsung e outras marcas usam os apps cadastrados. Nenhuma etapa de instalação solicita fotos ou áudio. Imagens/PDF são aceitos apenas para comprovante.

Renovar → localizar assinatura → plano/dispositivos/validade → renovar período → resumo → contratação/Pix. Trocar plano → humano, sem novo teste. Cadastro somente com teste é direcionado à contratação.

Suporte → verificar validade antes de orientar → acesso vencido oferece renovar/contratar; validade desconhecida vai para conferência; acesso válido usa IA opcional ou humano. Até duas orientações IA por conversa; falha/limite/informação insuficiente encaminha ao humano e pausa o bot.

## Teste único e limites

Um teste por cliente com telefone verificado, compartilhado entre canais. Telefone digitado para contato não modifica a identidade verificada. Importe/cadastre clientes antigos, inclusive vencidos, para bloqueá-los; não existe consulta automática à base do fornecedor. Quem usa outro número não pode ser identificado como a mesma pessoa automaticamente.

Inatividade de 10 minutos reinicia a etapa, preservando o histórico e o plano selecionado. A validade real do acesso vem do painel fornecedor: não é substituída por uma data inventada. Timeout de geração fica em conferência e não é repetido automaticamente.

## Operação e segurança

HTTPS em produção, cookie HttpOnly, verificação de origem/CSRF, senha com hash, opção 2FA, links e tokens criptografados. Segredos gerados automaticamente no modo único ficam em `runtime-secrets.json` no volume. Faça backup desse arquivo junto do banco; sem a chave, os dados criptografados não podem ser recuperados.

```sh
docker compose exec shelby-play python -m app.manage backup
docker compose exec shelby-play python -m app.manage enable-2fa
```

No EasyPanel use os mesmos comandos Python no console do serviço. A senha administrativa inicial é criada apenas se o banco não tem administrador. Alterar ADMIN_PASSWORD não redefine um login existente; use `python -m app.manage reset-password`.

A instalação recomendada suporta **uma réplica**, sem atualização com duas instâncias simultâneas. Banco SQLite e sessões exigem esse cuidado. O lançador encaminha encerramento aos três componentes e faz o serviço falhar se um deles encerrar, permitindo reinício pelo Docker. Os workers iniciam depois da API; autenticação externa segue necessária.

## Validação

Veja docs/VALIDACAO_1_5.md. Foram usadas respostas simuladas. Nenhum endpoint privado de geração foi chamado. O ambiente de entrega não possui Docker daemon; imagem Docker e implantação final devem ser verificadas no seu EasyPanel/Docker Desktop. Mercado Pago/Asaas não foram integrados nesta versão; Pix continua manual.


## Atualização visual V1.7.5
Consulte `docs/VISUAL_PREMIUM_V1_7_5.md`. Atualização sobre a V1.7.4, com painel azul royal, logo PNG sem círculo e sem mudanças de banco de dados.


## V1.7.6 — Chaves próprias experimentais

Consulte `docs/CHAVES_PROPRIAS_EXPERIMENTAIS.md` para gerar, revelar e substituir chaves no painel. Não são credenciais do BotBot e ainda não acionam testes.


## V1.8.1
Revisão adicional do visual real: ver `docs/VISUAL_PREMIUM_V1_7_8.md`.


Refinamento visual do painel: docs/VISUAL_PREMIUM_V1_8_1.md


## Atualização V1.9.0 — login final aprovado
- fundo do login trocado por arte limpa e centralizada no estilo da imagem aprovada
- card de login encurtado/compactado para desktop e celular
- mantida a logo dourada com o símbolo S acima do texto SHELBY SYSTEMS
- ajustes apenas na tela de login, sem alterar a lógica do sistema
