# Planilha Google — sincronização Shelby Systems

A planilha **“Shelby Systems — Clientes e operação”** é backup e consulta.
O Shelby continua sendo a fonte principal: editar a planilha não altera o Shelby.

## O que sincroniza

Clientes, interessados, pedidos, assinaturas, robôs/grupos, Shelby Coins,
suporte (somente metadados), autorizações de Marketing e financeiro, sempre
por ID, sem duplicar. A sincronização roda a cada 15 minutos quando ligada,
com fila, novas tentativas automáticas e registro do último sucesso/erro.

Nunca vão para a planilha: senha, token, sessão, chave, QR Code/código Pix,
comprovante, acesso do cliente nem conteúdo de entrega.

## Passo a passo (uma vez)

1. No Shelby, abra a configuração **Planilha Google** e toque em
   **Gerar código secreto**. Copie o código mostrado uma única vez.
   Não mande esse código no chat.
2. Abra a planilha no Google Sheets e toque em **Extensões → Apps Script**.
3. Apague o código de exemplo, cole o conteúdo de `Code.gs` e salve.
4. No Apps Script, abra **Configurações do projeto** (engrenagem) →
   **Propriedades do script** → **Adicionar propriedade do script**.
   - Propriedade: `SHELBY_SYNC_SECRET`
   - Valor: cole o código secreto gerado no Shelby.
   - Toque em **Salvar propriedades do script**.
5. Volte ao editor e toque em **Implantar → Nova implantação**.
   - Tipo: **App da Web**.
   - Executar como: **Eu**.
   - Quem pode acessar: **Qualquer pessoa**.
     Isso só permite chamar o endereço; sem o código secreto, o script recusa.
   - Toque em **Implantar** e autorize com a sua conta Google.
6. Copie o **URL do app da Web** terminado em `/exec`.
7. Volte ao Shelby, cole esse endereço em **Endereço da planilha**, ligue a
   sincronização e toque em **Salvar e testar**. Depois, **Sincronizar agora**.

## Se der erro

- “Código secreto inválido”: o código da propriedade do Apps Script não é o
  mesmo guardado no Shelby. Gere um novo no Shelby e troque nos dois lugares.
- Endereço inválido: use o URL do app da Web terminado em `/exec`, não o link
  normal da planilha.
- Depois de alterar o `Code.gs`, use **Implantar → Gerenciar implantações →
  editar → Nova versão**, para o endereço passar a usar o código novo.
