# Shelby Play Bot · v2.5.0 — Estúdio do Bot + Área do Cliente

## 1. Estúdio do Bot (Painel › Estúdio do Bot)

Edite as mensagens e os botões do bot sem mexer em código.

- **Etapas editáveis:** Boas-vindas/Menu principal, Conhecer a Shelby Play, Planos, Experimentar, Renovar acesso, Pagamento Pix (chave manual), Comprovante recebido, Suporte, Falar com atendente, Solicitação registrada, Etapa expirada.
- **Públicos:** Todos, Novo, Ativo, Vencido, Teste + canal (WhatsApp/Telegram).
  Prioridade: **público › canal › todos › texto padrão**.
  - Novo = sem assinatura e sem teste · Teste = já pediu teste · Ativo = assinatura dentro da validade · Vencido = assinatura vencida.
- **Variáveis:** `{nome}` `{primeiro_nome}` `{plano}` `{vencimento}` `{valor}` `{link_area_cliente}` `{saudacao}` `{pedido}` `{detalhes}` `{horario}` `{aviso_master}` `{situacao}` `{dispositivos}` `{chave_pix}` `{favorecido}` `{instituicao}`.
  Variáveis de pedido só têm valor nas etapas de pedido/pagamento.
- **Botões:** troque o texto de qualquer botão (contador avisa acima de 24 caracteres, limite das listas do WhatsApp). No menu principal, botões podem ser ocultados.
- **Prévia em bolha** ao vivo, com dados de exemplo.
- **Rascunho → Publicar:** nada muda para clientes até publicar. Cada publicação vira uma versão no **Histórico**; **Restaurar** republica uma cópia da versão escolhida; **Voltar ao fluxo padrão** desativa a personalização.
- **Sem publicação, o fluxo é idêntico (byte a byte) ao da v2.4.0.**

### Simulador
"Simular conversa" abre um chat que roda o **fluxo real** contra um **banco SQLite separado** (`DATA_DIR/studio_sandbox/`), com cliente fictício do público/canal escolhido.
- Nenhuma mensagem real é enviada, nenhum ticket/pedido real é criado.
- Pix sempre em modo manual de demonstração; IA de suporte e Master desativados; tokens e segredos não são copiados.
- Pode usar as alterações do editor (sem publicar) ou a versão publicada.
- Sandboxes com mais de 6 horas são apagadas automaticamente.

## 2. Área do Cliente (`/cliente`)

Portal de autoatendimento para os clientes.

- **Login:** telefone + código de 6 dígitos enviado **pelo próprio bot** no WhatsApp (Telegram como alternativa quando o WhatsApp não está conectado ou o cliente só tem Telegram).
  - Código válido por 5 min, 5 tentativas, 60 s entre pedidos, até 5 códigos/hora por número e 15/hora por IP.
  - Resposta sempre igual, exista ou não o cadastro (não revela clientes).
  - Códigos guardados apenas como hash.
- **Sessão:** cookie `shelby_cliente` httpOnly, SameSite=Lax, `Secure` em produção, 30 dias. Botão Sair encerra a sessão no servidor.
- **Início:** plano, dispositivos, situação (Ativo/Vencido/Teste), vencimento com **contagem regressiva** e histórico de pedidos.
- **Renovar:** períodos do plano atual (mesmo tier e nº de dispositivos, só preços ativos). Usa o **Pix já configurado** (Mercado Pago/Asaas/Efí): QR Code + copia e cola + confirmação automática por consulta a cada 5 s. Sem Pix automático, mostra a chave manual e aceita **upload do comprovante** (imagem/PDF até 5 MB). A confirmação também chega na conversa do bot.
- **Suporte:** abrir chamado, ver respostas da equipe e responder enquanto aberto.

### Administração (Painel › Área do Cliente)
- Ativar/desativar o portal (setting `client_area_enabled`, **desativado por padrão**).
- Link do portal para copiar.
- Chamados do portal com conversa, **Responder** e **Encerrar** (reaproveita `POST /api/tickets/{id}/action`; respostas de chamados do portal não vão para os workers).
- Use `{link_area_cliente}` no Estúdio para divulgar o portal.

## Configuração necessária
1. `BASE_URL` com **https** em produção (o link `{link_area_cliente}` e o cookie seguro dependem disso).
2. Ativar o portal em **Painel › Área do Cliente › Ativar portal**.
3. O cliente precisa ter telefone no cadastro (ou identidade WhatsApp/Telegram vinculada) para receber o código.
4. WhatsApp do bot conectado (ou Telegram) para entregar os códigos.

## Arquivos
- Novos: `app/studio.py`, `app/client_area.py`, `app/templates/cliente.html`, `app/static/shelby-play/studio.js|css`, `app/static/cliente/cliente.js|css`, `tests/test_v250.py`.
- Ajustes pontuais: `app/flow.py` (chave de etapa no `send`), `app/db.py` (esquemas), `app/main.py` (rotas e setting), `app/templates/panel.html` (inclui o Estúdio), `tests/conftest.py`.
- Banco: tabelas `bot_studio_versions`, `client_otps`, `client_sessions`; colunas `tickets.origin` e `tickets.subject` (migração automática).

## Testes
`pytest`: 208 testes (195 anteriores + 13 novos: OTP, sessão, limites, fallback Telegram, tickets, renovação manual/automática, publicação/segmentos/rollback, isolamento do simulador, fluxo idêntico sem publicação).
