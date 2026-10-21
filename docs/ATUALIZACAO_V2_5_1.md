# Atualização v2.5.1

- WhatsApp: o menu de opções não exibe mais o título "Shelby Play" no topo das mensagens. Fica só o texto do fluxo, o rodapé "Atendimento e vendas" e o botão "Ver opções".
- Saudação conforme o horário de Brasília: ☀️ Bom dia (05h–11h59), 🌤️ Boa tarde (12h–17h59), 🌙 Boa noite (18h–04h59), no lugar da mãozinha 👋.
- Estúdio do Bot: nova variável `{emoji_saudacao}`. Mensagens de boas-vindas já publicadas que começam com 👋 passam a usar o emoji do horário automaticamente.

Implantação: reimplantar **API shelby-play** (saudação) e **shelby-play-whatsapp** (título do menu). Telegram não muda.
Testes: 211 Python + 11 Node aprovados.
