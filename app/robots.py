"""Robôs de grupos (anti-link e gerenciador) — área do dono.

Cada robô é uma conta própria (service_accounts com purpose='robots'),
com sessão e número separados do atendimento e do Marketing: cada um
no seu quadrado. O painel configura; os workers aplicam nos grupos
marcados (anti-link, boas-vindas, anti-spam e comandos no grupo).
Menus e comandos são os ORIGINAIS de cada base (Akame Bot V10 /
Venom Base V4 / Lady V2 / Uzumaki V2 / Sakura Bot / Sakura Bot V6 do M. Scheyot / Aleatory / Takeshi Bot), portados sem executar o código das bases e sem as
travas (exploits), sem menu +18 e sem consultas de dados pessoais.
"""
import io
import json
import os
import re
import shutil
import time
import zipfile
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
import httpx

from .db import audit, db
from .security import decrypt, encrypt

SCHEMA = """
CREATE TABLE IF NOT EXISTS robot_configs(account_id INTEGER PRIMARY KEY REFERENCES service_accounts(id),profile TEXT DEFAULT 'akame',antilink INTEGER DEFAULT 1,welcome INTEGER DEFAULT 1,antispam INTEGER DEFAULT 1,interactions INTEGER DEFAULT 1,updated REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_groups(account_id INTEGER REFERENCES service_accounts(id),peer TEXT,protected INTEGER DEFAULT 0,updated REAL DEFAULT 0,PRIMARY KEY(account_id,peer));
CREATE TABLE IF NOT EXISTS robot_logs(id INTEGER PRIMARY KEY,account_id INTEGER REFERENCES service_accounts(id),level TEXT DEFAULT 'info',message TEXT,created REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS robot_logs_account_id_id ON robot_logs(account_id,id);
"""

def upgrade(c):
    """Colunas da área master v7 (configurar + subir arquivo + controles)."""
    c.execute("CREATE TABLE IF NOT EXISTS robot_logs(id INTEGER PRIMARY KEY,account_id INTEGER REFERENCES service_accounts(id),level TEXT DEFAULT 'info',message TEXT,created REAL DEFAULT 0)")
    c.execute("CREATE INDEX IF NOT EXISTS robot_logs_account_id_id ON robot_logs(account_id,id)")
    c.execute("CREATE TABLE IF NOT EXISTS robot_file_versions(id INTEGER PRIMARY KEY,account_id INTEGER REFERENCES service_accounts(id),file_key TEXT,content TEXT DEFAULT '',created REAL DEFAULT 0,note TEXT DEFAULT '')")
    c.execute("CREATE INDEX IF NOT EXISTS robot_file_versions_account ON robot_file_versions(account_id,file_key,id)")
    cols = {r["name"] for r in c.execute("PRAGMA table_info(robot_configs)")}
    for name, definition in [
            ("prefix", "TEXT DEFAULT '!'"), ("owner_name", "TEXT DEFAULT ''"),
            ("owner_number", "TEXT DEFAULT ''"), ("authorized_admins", "TEXT DEFAULT '[]'"),
            ("bot_number", "TEXT DEFAULT ''"), ("state", "TEXT DEFAULT 'running'"),
            ("description", "TEXT DEFAULT ''"), ("source_name", "TEXT DEFAULT ''"),
            ("commands", "TEXT DEFAULT ''"),
            ("settings", "TEXT DEFAULT '{}'")]:
        if name not in cols:
            c.execute(f"ALTER TABLE robot_configs ADD COLUMN {name} {definition}")

AKAME_COMMANDS = ['Menudono', 'Menuadm', 'Menuvip', 'Efeitosimg', 'Logos', 'Brincadeiras', 'Menucoins', 'Bug', 'Sugestao', 'Avalie', 'Ping', 'Atividade', 'Rankativo', 'Checkativo', 'Ranklevel', 'Consultar_vip', 'Dados', 'Infobemvindo', 'Idiomas', 'Infodono', 'Infoaluguel', 'Infocmdvip', 'Infovip', 'Play', 'Playvid', 'Playdoc', 'Playmix', 'Shazam', 'Audiomeme', 'Spotify', 'Tiktok', 'Tiktokaudio', 'Instagram', 'Instaaudio', 'Threads', 'Kwai', 'Multidl', 'Soundcloud', 'Mediafire', 'Googledrive', 'Pinterestmp4', 'Gerarlink', 'Pensador', 'Nasa', 'Clima', 'Book', 'Movie', 'Imdb', 'Imdbinfo', 'Animetv', 'Serie', 'Lyrics', 'Lyrics2', 'Playstore', 'Aptoide', 'Happymod', 'Uptodown', 'Receita', 'Signo', 'Amazon', 'Googlesrc', 'Memedroid', 'iFunnyvideo', 'Wikipedia', 'Pinterest', 'Gimage', 'Ytplaylist', 'Ytsearch', 'Scep', 'Promocell', 'Igsh', 'Gemini', 'Bard', 'Summerize', 'Totext', 'Gpt', 'Gpt-3.5', 'Imagine', 'Redacao', 'Getnoticias', 'Esportenews', 'Gamenews', 'Brasileirao', 'Bbb24news', 'Ttp', 'Fsticker', 'Sticker', 'Toimg', 'Stmetadata', 'Attp', 'Roubar', 'Take', 'Rgtake', 'Qc', 'Figuweb', 'Rntake', 'Gtts', 'Tagme', 'Emoji', 'Emojimix', 'Tabela', 'Conselhobiblico', 'Cantadas', 'Conselhos', 'Simi', 'Perfil', 'Calcular', 'Morechat', 'Obesidade', 'Contardias', 'Fazernick', 'Ptvmsg', 'Traduzir', 'Listaddd', 'Listaddi', 'Tinyurl', 'Cuttly', 'Bitly', 'Dinextenso', 'Validarcnpj', 'Validarcpf', 'Qrcode', 'Antiimg', 'Antivideo', 'Antiaudio', 'Antisticker', 'Antiloc', 'Anticontato', 'Antiddd', 'Antidoc', 'Antilinkgp', 'Antilinkhard', 'Antilinkeasy', 'Antifake', 'Antinotas', 'Antipalavra', 'Anticatalogo', 'Antipalavrao', 'Limitecaracteres', 'Bemvindo', 'Bemvindo2', 'Simih', 'Autosticker', 'Autorepo', 'Leveling', 'Odelete', 'x9', 'So_adm', 'Limitecomandos', 'Ephemeral', 'Multiprefixo', 'Tempocmd', 'Antiddd-list', 'Add_ddd', 'Del_ddd', 'Legenda_imagem', 'Legenda_video', 'Legenda_estrangeiro', 'Legendabv', 'Legendasaiu', 'Legendabv2', 'Legendasaiu2', 'Autorizar', 'Listanegra', 'Tirardalista', 'ListanegraG', 'TirardalistaG', 'Add_prefixo', 'Tirar_prefixo', 'Banghost', 'Mutelist', 'Mute', 'Desmute', 'Add', 'Reviver', 'Kick', 'Ban', 'Promover', 'Rebaixar', 'Rmphotogp', 'Descgp', 'Nomegp', 'Totag', 'Grupo', 'Status', 'Limpar', 'Atividades', 'Linkgp', 'Revlinkgp', 'Grupoinfo', 'Blockcmdgp', 'Unblockcmdgp', 'Listbcmdgp', 'Hidetag', 'Marcar', 'Marcar2', 'Setprefix', 'Fotomenu', 'Fundobemvindo', 'Fundosaiu', 'Fundolevel', 'Servip', 'Listagp', 'Antipalavrão', 'Antiligar', 'Fazertm', 'Rgtm', 'Tirardatm', 'Listatm', 'Visualizarmsg', 'Verificado-global', 'Audio-menu', 'Addpalavra', 'Delpalavra', 'Ausente', 'Ativo', 'Modoaluguel', 'Addrent', 'Tirarrent', 'Delrent', 'Cortesia24', 'Listrent', 'Lastrent', 'Codelistrent', 'Gerarcoderent', 'Delcoderent', 'Gerarcodecort', 'Delvip', 'Addvip', 'Cmdviplist', 'Viplist', 'Addcmdvip', 'Delcmdvip', 'Wprivacyph', 'Wprivacygp', 'Blockcmdg', 'Unblockcmdg', 'Listbcmdglobal', 'Blockuser', 'Unblockuser', 'Bangp', 'Unbangp', 'Addlevel', 'Tirarlevel', 'Addxp', 'Tirarxp', 'Blocklevellist', 'Blocklevel', 'Unblocklevel', 'Rmlevel', 'Pubgv', 'Natalmsg', 'Anonovo', 'Trigrev', 'Googlesg', 'Grafite', 'Pubg', 'Ffbanner', 'Mascoteavatar', 'Gameplay', 'Brilhante', 'Blur', 'Goldt', 'Vietnam', 'Tela', 'Seta', 'Angelwing', 'Hackneon', 'Fpsmascote', 'Equipemascote', 'Txtquadrinhos', 'Frozen', '3dsilver', 'Starballons', 'Goldtext', 'Ffavatar', 'Mascotegame', 'Wingeffect', 'Angelglx', 'Blackpink', 'Gizquadro', 'Logogame', 'Girlmascote', 'Smoke', 'Fire', 'Romantic', 'Narutologo', 'Lovemsg', 'Lovemsg2', 'Lovemsg3', 'Papel', 'Coffecup', 'Coffecup2', 'Florwooden', 'Madeira', 'Lobometal', 'Neon2', 'Cup', 'Txtborboleta', 'Harryp', 'Metalgold', 'Cemiterio', 'Shadow', 'Shadow-sky', 'Flaming', 'Efeitoneon', 'Metallic', 'Naruto', 'Under-grass', 'Harry-potter', 'Picture-of-love', 'Flower-typography', 'Carved-wood', 'Butterfly', 'Night-sky', 'Illuminated-metallic', 'Sweet-candy', 'Videolento', 'Videorapido', 'Videocontrario', 'Audiolento', 'Audiorapido', 'Grave', 'Grave2', 'Esquilo', 'Estourar', 'Bass', 'Bass2', 'Vozmenino', 'Jogodavelha', 'Vab', 'Eununca', 'Ppt', 'Gay', 'Feio', 'Corno', 'Vesgo', 'Bebado', 'Gostoso', 'Gostosa', 'Sigma', 'Beta', 'Baiano', 'Baiana', 'Carioca', 'Louco', 'Louca', 'Safada', 'Safado', 'Macaco', 'Macaca', 'Puta', 'Beijo', 'Matar', 'Tapa', 'Chute', 'Dogolpe', 'Nazista', 'Chance', 'Surubao', 'Casal', 'Quando', 'Mencionar', 'Death', 'Rankgay', 'Rankgado', 'Rankcorno', 'Rankgostoso', 'Rankgostosa', 'Ranknazista', 'Rankotakus', 'Rankpau', 'Ranksigma', 'Rankbeta', 'Rankbaiano', 'Rankbaiana', 'Rankcarioca', 'Ranksafado', 'Ranksafada', 'Ranklouco', 'Ranklouca', 'Rankmacaco', 'Rankmacaca', 'Rankputa', 'Comunismo', 'Bolsonaro', 'Bnw', 'Beautiful', 'Affect', 'Del', 'Circle', 'Dither', 'Facepalm', 'Invert', 'Lgbt', 'Magik', 'Rotate', 'Rip', 'Jail', 'Trash', 'Pixelate', 'Sepia', 'Wanted', 'Wasted', 'Enhance', 'Tozombie', 'Toanime', 'Togta']
VENOM_COMMANDS = ['menu', 'sticker', 'stickergif', 'calcular', 'toimg', 'tomp4', 'imagem', 'enquete', 'gif', 'gif-legenda', 'video', 'documento', 'figurinha', 'audio-mp3', 'nota-devoz', 'localização', 'imagem-legenda', 'video-legenda', 'fotobot', 'bloquear', 'desbloquear', 'enviar-loc', 'fazer-loc', 'clonarperfil', 'deletar', 'visuunica', 'privado', 'público', 'ban', 'add', 'promover', 'rebaixar', 'linkgrupo', 'revogarlink', 'marcar', 'hidetag', 'grupo', 'nomegp', 'descrição', 'fotogrupo', 'antilink', 'antipalavrao', 'entrar']
LADY_COMMANDS = ['menu', 'Menuadm', 'Menudono', 'Menuanime', 'wallpaper', 'tiktokvd', 'tiktokad', 'Play', 'Playvideo', 'anagrama', 'ppt', 'adivinhação', 'alugar', 'comprabt', 'convite', 'ping', 'metadinha', 'metadinha2', 'metadinha3', 'perfil', 'google', 'encurtalink', 'ddd', 'listabr', 'listafake', 'bug', 'avalie', 'novocmd', 'antilink', 'Bemvindo', 'antiaudio', 'antivideo', 'tagall', 'marcar', 'Antiimg', 'antisticker', 'autoreação', 'autofig', 'hidetag', 'descgp', 'nomegp', 'fotogp', 'limpar', 'delete', 'd', 'novolink', 'infogp', 'status', 'ban', 'sairgp', 'reviver', 'kick', 'add', 'linkgp', 'promover', 'rebaixar', 'dellistanegra', 'addlistanegra', 'addlista', 'dellista', 'listban', 'autoban', 'kickfake', 'banfake', 'configp', 'clima', 'premiumlist', 'fazernick', 'Gadometro', 'Chance', 'casal', 'shipo', 'alma-gemeas', 'gay', 'feio', 'vesgo', 'bebado', 'gado', 'gostoso', 'gostosa', 'rankgay', 'rankgado', 'rankcorno', 'sticker', 'roubar', 'rename', 'sfundo', 'clear', 'abrirgp', 'fechagp', 'addpremium', 'delpremium', 'bangp', 'unbangp', 'arquivargp', 'entrar', 'antipv', 'sermembro', 'listagp', 'serpremium', 'cosplay', 'waifu', 'waifu2', 'yotsuba', 'shinomiya', 'yumeko', 'tejina', 'chiho', 'shizuka', 'boruto', 'kagori', 'kaga', 'kotori', 'mikasa', 'akiyama', 'hinata', 'minato', 'naruto', 'nezuko', 'yuki', 'hestia', 'emilia', 'itachi', 'madara', 'sasuke', 'deidara', 'sakura', 'tsunade', 'wallpaper1', 'wallpaper2', 'wallpaper3', 'wallpaper4', 'wallpaper5', 'wallpaper6', 'wallpaper7', 'wallpaper8', 'wallpaper9', 'teste', 'Menu_Adm', 'Menu_Anime', 'Menu_Dono', 'menuwallpaper', 'play_video', 'ytmp4', 'play_audio', 'ytmp3', 'playvd', 'playaudio', 'elaina', 'meme', 'simih2', 'autoresponder', 'simi', 'emoji2', 'emoji-mix', 'emojimix', 'gerarlink', 'imgpralink', 'telegra.ph', 'videourl', 'videopralink', 'recentes', 'totag', 'cita', 'antilinkgp', 'menulogos', 'logos', 'infodono', 'dono', 'grupoinfo', 'infogrupo', 'gpinfo', 'regras', 'x4', '4x4', 'x6', '6x6', 'linkgroup', 'promote', 'grupo', 'redefinir', 'setfotogp', 'descriçãogp', 'fotobot', 'autofig-gp', 'autoreacao', 'autoreact', 'leave', 'mute', 'unmute', 'gp', 'msgdiretagp', 'antidocumento', 'antidoc', 'fstiker', 'fsticker', 'f', 's', 'stickergif', 'sgif', 'figu', 'st', 'stk', 'rankgostosos', 'rankgostoso', 'rankhetero', 'lindo', 'Menudownload', 'download', 'figfundo', 'figvideo', 'figusemfundo', 'emoji', 'gay1', 'getquoted', 'serprem', 'speed', 'recusar', 'join', 'leveling', 'level', 'report', 'ia', 'play4', 'audio', 'ytaudio', 'tiktok', 'tiktokaud', 'gpwhatsapp', 'gruposwhats', 'gruposwa', 'jokenpo', 'gtts', 'calcular', 'ranklevel', 'rl', 'rank', 'tempo', 'walpaperanime', 'deletar', 'apagar', 'del']
UZUMAKI_COMMANDS = ['menu', 'Menuadm', 'Menudono', 'Menuanime', 'Menulogos', 'Menupremium', 'Menubrincadeiras', 'Menudownload', 'Menufig', 'Menulist', 'totag', 'cita', 'hidetag', 'antiimg', 'antilinkgp', 'antilink', 'arquivargp', 'logos', 'gpofc', 'infodono', 'dono', 'grupoinfo', 'infogrupo', 'infogp', 'gpinfo', 'regras', 'status', 'configp', 'configuração', 'ajuda', 'grupo', 'kickfake', 'banfake', 'bemvindo', 'autoban', 'listban', 'addlistanegra', 'addlista', 'dellistanegra', 'dellista', 'linkgp', 'linkgroup', 'promover', 'promote', 'rebaixar', 'reviver', 'add', 'sairgp', 'abrirgp', 'fechagp', 'novolink', 'redefinir', 'setfotogp', 'fotogp', 'nomegp', 'descgp', 'descriçãogp', 'fotobot', 'autofig-gp', 'autofig', 'autoreação', 'autoreacao', 'autoreact', 'antisticker', 'tagall', 'marcar', 'antivideo', 'antiaudio', 'antidocumento', 'antidoc', 'antipv', 'playmp3', 'ytmp3', 'play', 'ytsearch', 'ytmp00', 'ytmp4', 'playmp4', 'menuu', 's', 'stickergif', 'sgif', 'f', 'figu', 'st', 'stk', 'brincadeira', 'rankgay', 'rankcorno', 'rankhetero', 'vesgo', 'bebado', 'feio', 'lindo', 'linda', 'gostoso', 'gostosa', 'gado', 'gay', 'alma-gemeas', 'shipo', 'download', 'menufigurinhas', 'figfundo', 'figvideo', 'figusemfundo', 'sfundo', 'rename', 'roubar', 'emoji', 'chance', 'gadometro', 'gay1', 'Fazernick', 'getquoted', 'encurtalink', 'ddd', 'listagp', 'sermembro', 'addpremium', 'delpremium', 'listafake', 'listabr', 'serpremium', 'serprem', 'google', 'metadinha', 'metadinha2', 'metadinha3', 'speed', 'ping', 'convite', 'recusar', 'join', 'entrar', 'escudo', 'america', 'lava', 'demon', 'demongreen', 'metalfire', 'thunder', 'neongreen', 'neontxt', 'rainbow', 'ice', 'lapis', 'lápis', 'gameov', 'gameover', '3dstone', 'fiction', 'wall', 'break', 'blood', 'joker', 'jokerlogo', 'natal', 'asfalto', 'neon3d', 'neon', 'ossos', 'jeans', 'metalblue', 'carbon', 'pink', 'style', 'vidro', 'areia', 'neve', 'neon3', 'nuvem', 'horror', 'matrix', 'transformer', 'berry', 'luxury', 'colaq', 'thunderv2', 'demonfire', 'neondevil', 'cattxt', 'glitch2', 'grafity', 'steel', 'marvel', 'stone', 'space', 'halloween', 'tiktokvd', 'premiumlist', 'play2', 'play3', 'casal', 'leveling', 'anagrama', 'level', 'ttp', 'attp', 'attp6', 'attp5', 'attp4', 'attp3', 'attp2', 'perfil', 'cosplay', 'waifu', 'waifu2', 'yotsuba', 'shinomiya', 'yumeko', 'tejina', 'chiho', 'shizuka', 'boruto', 'kagori', 'kaga', 'kotori', 'mikasa', 'akiyama', 'hinata', 'minato', 'naruto', 'nezuko', 'yuki', 'hestia', 'emilia', 'itachi', 'madara', 'sasuke', 'deidara', 'sakura', 'tsunade', 'report', 'bug', 'novocmd', 'ban', 'kick', 'play4', 'audio', 'ytaudio', 'tiktok', 'tiktokaud', 'ppt', 'gpwhatsapp', 'gruposwhats', 'gruposwa', 'jokenpo', 'adivinhação', 'jogodavelha', 'resetarvelha', 'resetavelha', 'resetarv', 'resetav', 'rv', 'avalie', 'gtts', 'calcular', 'ranklevel', 'rl', 'rank', 'clima', 'tempo', 'alugar', 'comprabt', 'bangp', 'unbangp', 'limpar', 'clear', 'walpaperanime', 'deletar', 'apagar', 'delete', 'del', 'd', 'ytvideo', 'playaudio', 'rankgostosas', 'rankgostosa', 'rankotakus', 'rankgostosos', 'rankgostoso', 'tomp3', 'mediafire', 'pinterest']
SAKURA_COMMANDS = ['dono', 'menudono', 'menuadm', 'brincadeiras', 'ping', 'info', 'owner', 'kick', 'promote', 'demote', 'linkgp2', 'urlink', 'ban', 'unban', 'mutar', 'desmutar', 'perfil', 'meta', 'toaudios', 'correios', 'piada', 'detetive', 'biblia', 'baixaryt', 'playmusic', 'mega', 'mediafire', 'base', 'figurinha', 'recortar', 'meses', 'toimg', 'status', 'pinterest', 'calcular', 'calendario', 'pinterestvid', 'modobrincadeira', 'autofigu', 'simi', 'ativargp', 'desativargp', 'fixar', 'anti_mencionar', 'antienquete', 'anticanal', 'marcarbot', 'antigore', 'antispam', 'antiligacao', 'antiporno', 'desfixar', 'fotogp', 'apresentar', 'antiimg', 'antilink', 'recrutar', 'so_adm', 'channel', 'gppv', 'ativacoes', 'delpalavra', 'avalia', 'aceitar', 'recusar', 'deletimg', 'revelarvisu', 'listapalavrão', 'addpalavra', 'antipalavrão', 'contador', 'analisar', 'ativarsair', 'bemvindo1', 'legendasaiu', 'comandos', 'bemvindo2', 'legendabv', 'nomegp', 'descgp', 'limpar', 'ademoji', 'antinotas', 'antidoc', 'antictt', 'antisticker', 'antiaudio', 'antiloc', 'anticatalog', 'antiemoji', 'marcar', 'linkgp', 'antipv3', 'encurtalink', 'uploadapi', 'odelete', 'autorepo', 'resetarlink', 'antivideo', 'audio-menu', 'criargp', 'atropelar', 'afogar', 'rankjob', 'chute', 'bruxo', 'plaq1', 'plaq2', 'plaq3', 'plaq5', 'plaq6', 'plaq7', 'vesgo', 'morder', 'shippo', 'lindo', 'linda', 'gostosa', 'gostoso', 'bebado', 'metadinha', 'namorar', 'abraço', 'rankgostosas', 'fundosair', 'grupo', 'antifake', 'fotomenu', 'fotobot', 'nomebot', 'conexao', 'arquivargps', 'lertexto', 'transcrever', 'del_ia', 'IA', 'Lista', 'listagp', 'bangp', 'unbangp', 'ativar-grupo', 'arquivargp', 'del', 'ativicch', 'prefixatv', 'sermembro', 'wprivacygp', 'rajarlink', 'setprefix', 'nick-dono', 'imgmenu', 'tts', 'audio', 'ia', 'antisticker18', 'donos', 'visuunica', 'ddd', 'dddi', 'perfil7', 'cases', 'plaq4', 'recado', 'catbox', 'figurinhas', 'menu', 'bug_list', 'download', 'gerarlink', 'instagram', 'pintereste', 'baixartiktok', 'toaudio', 'addsimi', 'linkgroup3', 'uploadaudio', 'grupos', 'removelimite', 'ytmp4', 'tomp3', 'upload', 'videokawaii', 'antipv', 'removerfake', 'antiflodar', 'antitravas', 'legenda_antifake', 'gerarlinkzap', 'criador', 'suporte-dono', 'linkgroup2', 'welcome', 'apr', 'prefixo', 'antipalavrao', 'antipalavra', 'reflexao', 'data', 'cal', 'verificado-global', 'verificado', 'play', 'playaudio', 'ytmp3', 'playmp3', 'gerarnick', 'antireagir', 'reg', 'registrarme', 'registrame', 'rg', 'anotar', 'apagarnotas', 'ticket', 'menuprincipal', 'chutar', 'tabela', 'wame', 'wa', 'shortlink', 'imgaleatoria', 'aluguel', 'preço', 'setchannel', 'convite', 'join', 'entrar', 'profissao', 'pin', 'clima', 'report', 'bug', 'novocmd', 'autorizar', 'audio-google', 'infobot', 'rvisu', 'open', 'ping2', 'so_dono', 'perfil2', 'figuanime', 'figucoreana', 'tagme', 'rgtake', 'nome-bot', 'fundomenu', 'figuemoji', 'fotoperfil', 'getquoted', 'catalogo', 'linkgroup', 'grupoinfo', 'correio', 'lista', 'sairgp', 'video', 'meses1', 'calculadora', 'fot', 'group']
SAKURA_V6_COMMANDS = ['menu', 'figurinhas', 'menuplay', 'menuvip', 'listavip', 'menulogos', 'menuadm', 'menulider', 'infomestre', 'viraraudio', 'videolento', 'videorapido', 'Videocontrario', 'Audiolento', 'Audiorapido', 'Grave', 'Grave2', 'robot', 'Esquilo', 'Estourar', 'estourar2', 'Bass', 'Bass2', 'Bass3', 'Vozmenino', 'tupai', 'reverse', 'fat', 'deep', 'earrape', 'falar', 'faustao', 'chapolin', 'scheyot', 'eminem', 'negobam', 'Legenda', 'Procurado', 'Preso', 'Lixo', 'Deletef', 'Morto', 'Lgbt', 'Merda', 'borrar', 'noturno', 'wasted', 'trigger', 'akinator', 'eununca', 'forca', 'jogodavelha', 'ppt', 'ttt', 'jogar', 'quizanimais', 'anagrama', 'linda', 'lindo', 'gostosa', 'gostoso', 'Gay', 'Feio', 'Corno', 'Vesgo', 'Bebado', 'Beijo', 'Matar', 'Tapa', 'Chute', 'golpista', 'Nazista', 'Chance', 'Casal', 'Rankgay', 'Rankgado', 'Rankcorno', 'Rankgostoso', 'Rankgostosa', 'Ranknazista', 'Rankotakus', 'Rankpau', 'googlesg', 'bolsonaro', 'perfil', 'fixapessoal', 'nick', 'appsvip', 'netflix', 'level', 'Atividade', 'tempo', 'status', 'Rankativos', 'Rankanativos', 'Conselho', 'check', 'listapalavrao', 'Ranklevel', 'admins', 'bug', 'avalie', 'sugestão', 'convite', 'lideres', 'rafa', 'sakura', 'marqueme', 'correio', 'traduzir', 'Emoji2', 'semoji', 'repetir', 'playstore', 'print', 'Tabela', 'celular', 'sn', 'Frases', 'Calcular', 'Bot', 'dono', 'criador', 'alugar', 'pix', 'ban', 'kick', 'ban2', 'listanegra', 'tirardalista', 'infolistanegra', 'listban', 'reviver', 'add', 'promover', 'rebaixar', 'apr', 'digt', 'papof', 'linkgp', 'sorteio', 'sorteio2', 'infosorteio', 'sorteionumero', 'votação', 'infovotação', 'limpar', 'totag', 'marcar', 'marcar2', 'marcarwa', 'hidtag', 'atividades', 'criartabela', 'tabelagp', 'grupoinfo', 'listfake', 'anotar', 'tirarnota', 'anotacoes', 'infonotação', 'revelaranimal', 'revelaranime', 'resetvelha', 'reset', 'enquete', 'regras', 'grupo', 'fechargp', 'abrirgp', 'infocontador', 'bemvindo', 'infobv', 'bemvindo2', 'legendabv', 'legendabv2', 'legendasaiu', 'legendasaiu2', 'fotogp', 'descgp', 'nomegp', 'novolik', 'divug', 'autofigurinha', 'antiporno', 'antinotas', 'antidocumento', 'antifigurinha', 'antiloc', 'anticontato', 'antilink', 'antilinkgp', 'Antiviewonce', 'antifake', 'limitetexto', 'infolimitetexto', 'antiimagem', 'antiaudio', 'antivideo', 'simih', 'simih2', 'ranqueada', 'autoresposta', 'modogamer', 'modozoeira', 'servip', 'addvip', 'delvip', 'ausente', 'voltei', 'block', 'unblock', 'blocklist', 'sermembro', 'listagp', 'entrar', 'sair', 'limparmsg', 'online', 'ganharlevel', 'ganharxp', 'bangp', 'unbangp', 'idgp', 'avisogp', 'boton', 'botoff', 'arquivargp', 'numero-dono', 'Nick-dono', 'nome-bot', 'novoprefixo', 'fotobot', 'infobemvindo', 'fotomenu', 'blockcmd', 'unblockcmd', 'listacomandos', 'limitec', 'antipv', 'antipvon', 'antipvoff', 'antiligar', 'antipalavrão', 'addpalavra', 'delpalavra', 'infopalavrao', 'lorde', 'coronel', 'major', 'capitão', 'tenente', 'sargento', 'vemqrcode', 'corrigir', 'play', 'play2', 'playvideo', 'playvoz', 'instavideo', 'instaaudio', 'tiktokvideo', 'tiktokaudio', 'instagram_video', 'instagram_audio', 'tiktok_video', 'tiktok_audio', 'facebook_video', 'facebook_audio', 'twitter_video', 'twitter_audio', 'buscar', 'busque', 'imgpralink', 'Videopralink', 'mediafire', 'itunes', 's', 'f', 'sticker', 'Attp', 'Attp2', 'Attp3', 'Attp4', 'Attp5', 'Attp6', 'ttp', 'ttp1', 'ttp2', 'ttp3', 'ttp4', 'ttp5', 'ttp6', 'emoji', 'bully', 'cuddle', 'hug', 'lick', 'pat', 'smug', 'bonk', 'yeet', 'blush', 'wave', 'highfive', 'handhold', 'nom', 'bite', 'glomp', 'slap', 'kill', 'happy', 'wink', 'dance', 'cringe', 'poke', 'kiss', 'cry', 'smile', 'Fsticker', 'Toimg', 'togif', 'sfundo', 'placaloli', 'anime', 'roblox', 'meme', 'desenho', 'raiva', 'engraçadas', 'coreana', 'Glitch', 'Glitch3', 'Grafity', 'Space', 'Marvel', 'GamePlay', 'Stone', 'Steel', 'Ffbanner', 'america', 'Mascoteavatar', 'Txtquadrinhos', 'HackNeon', 'EquipeMascote', 'FFavatar', 'Gizquadro', 'Angelglx', 'WingEffect', 'Angelwing', 'Blackpink', 'Girlmascote', 'Mascotegame', 'Fpsmascote', 'Logogame', 'Glitch2', '3DGold', 'shadow', 'efeitoneon', 'cemiterio', 'metalgold', 'narutologo', 'fire', 'romantic', 'smoke', 'papel', 'lovemsg', 'lovemsg2', 'lovemsg3', 'coffecup', 'coffecup2', 'cup', 'florwooden', 'lobometal', 'harryp', 'txtborboleta', 'madeira', 'escudo', 'transformer', 'demongreen', 'wetglass', 'toxic', 'neondevil', 'neongreen', 'Lava', 'Halloween', 'DemonFire', 'Thunderv2', 'Thunder', 'Colaq', 'Luxury', 'Berry', 'Matrix', 'Horror', 'Nuvem', 'Neon', 'Neon1', 'Neon2', 'Neon3d', 'Neon3', 'Neve', 'Areia', 'Vidro', 'Style', 'Pink', 'Carbon', 'Tetalblue', 'Jeans', 'Ossos', 'Asfalto', 'Natal', 'Joker', 'Blood', 'Break', 'Fiction', '3dstone', 'Lapis', 'Gelo', 'Rainbow', 'Metalfire', 'Delete', 'Lerfoto', 'Encurtalink', 'roubar', 'ping', 'animes', 'metadinha2', 'plaq', 'plaq2', 'plaq3', 'plaq4', 'plaq5', 'pesquisar', 'corretor', 'grupos', 'gitclone', 'filme']
ALEATORY_COMMANDS = ['infopalavrão', 'infolistanegra', 'infobancarac', 'infovotação', 'infocontador', 'infosorteio', 'infobot', 'bug', 'avalie', 'sugestao', 'menudono', 'efeitosimg', 'menuadm', 'menupremium', 'logos', 'brincadeiras', 'alteradores', 'play', 'play2', 'play3', 'play4', 'jooxplay', 'playmp4', 'ytmp4', 'ytmp3', 'facemp4', 'playstore', 'ytsearch', 'mediafire', 'imgpralink', 'videopralink', 'ping', 'bateria', 'gitdobot', 'atividade', 'rankativo', 'checkativo', 'tabela', 'ranklevel', 'ppt', 'jogodavelha', 'quizanime', 'quizanimais', 'anagrama', 'fsticker', 'sticker', 'togif', 'toimg', 'attp', 'ttp', 'attp2', 'attp3', 'attp4', 'attp5', 'attp6', 'ttm', 'ttm2', 'ttm3', 'ttm4', 'gtts', 'tagme', 'emoji', 'conselhobiblico', 'simi', 'perfil', 'tomp3', 'frases', 'fazernick', 'bot', 'kick', 'ban', 'promover', 'rebaixar', 'totag', 'grupo', 'nomegp', 'status', 'limpar', 'atividades', 'linkgp', 'grupoinfo', 'hidetag', 'marcar', 'antidocumento', 'antiloc', 'antilink', 'antilinkhard', 'antifake', 'bemvindo', 'antiimg', 'antiaudio', 'antivideo', 'leveling', 'simih', 'blockcmd', 'unblockcmd', 'legendabv', 'legendasaiu', 'fundobemvindo', 'fundosaiu', 'serpremium', 'listabt', 'listagp', 'limparmsg', 'antipalavrão', 'antiligar', 'antipv', 'addpalavra', 'delpalavra', 'antipvon', 'antipvoff', 'ativo', 'ausente', 'delpremium', 'addpremium', 'fotobot', 'descriçãogp', 'block', 'unblock', 'setprefix', 'bangp', 'unbangp', 'dono2', 'dono3', 'dono4', 'dono5', 'gay', 'feio', 'corno', 'vesgo', 'bebado', 'gostoso', 'gostosa', 'beijo', 'matar', 'tapa', 'chute', 'dogolpe', 'nazista', 'chance', 'casal', 'rankgay', 'rankgado', 'rankcorno', 'rankgostoso', 'rankgostosa', 'ranknazista', 'rankotakus', 'rankpau', 'calunia', 'triggered', 'paisagem', 'qbcabeça', 'legenda', 'vidroqb', 'deletef', 'petmak', 'zombie', 'arteft', 'effect', 'wanted', 'firef', 'preso', 'trash', 'cubof', 'figuborrada', 'gtav', 'rip', 'videolento', 'videorapido', 'videocontrario', 'audiolento', 'audiorapido', 'grave', 'grave2', 'fast', 'esquilo', 'estourar', 'bass', 'bass2', 'vozmenino', 'plaq', 'plaq2', 'plaq3', 'plaq4', 'plaq5', 'placaloli', 'transformer', 'narutologo', 'thunderv2', 'thunder', 'lobometal', 'glitch', 'america', 'demongreen', 'metalgold', 'crossfire', 'shadow', 'wetglass', 'butterfly', 'grass', 'logogame', 'goldplay', 'silverplay', 'folha', 'folha2', 'folha3', 'folha4', 'folha5', 'neondevil', 'show', 'bracelet', 'placa', 'copo', 'papel', 'madeira', 'grafity', 'toxic', 'harryp', 'wooden', 'romantic', 'Gold', 'neon', 'neon2', 'neon3', 'neon4', 'comporn', 'comentarioL', '8bit', 'cemiterio', 'googlelogo', 'flower', 'batle', 'coffe', 'coffe2', 'pubg', 'horror', 'fire', 'stone', 'break', 'hallowen', 'vidro', 'carbon', 'metalblue', 'pink', 'colaq', 'ossos', 'blood', 'areia', 'natal', 'style', 'neve', 'space', 'jokerlogo', 'love', 'larva', 'luxury', 'steel', 'delete', 'ddd', 'premiumlist', 'rename', 'metadinha', 'lerfoto', 'encurtalink', 'menu', 'infodono', 'dono']
TAKESHI_COMMANDS = ['menuadmin', 'attp', 'brat', 'bratvid', 'exemplosdemensagens', 'fakechat', 'gerarlink', 'info', 'level', 'meulid', 'perfil', 'ping', 'rank', 'rawmessage', 'rename', 'removebg', 'sticker', 'stickeraudio', 'suporte', 'togif', 'toimage', 'tomp3', 'ttp', 'ytsearch', 'horoscopo', 'facebook', 'instagram', 'playaudio', 'playvideo', 'pinterest', 'tiktok', 'tiktokaudio', 'xtwitter', 'ytmp3', 'ytmp4', 'abracar', 'beijar', 'dado', 'jantar', 'lutar', 'matar', 'socar', 'tubes', 'claude', 'deepseek', 'deepseek41', 'flux', 'gemini', 'glm', 'gpt56luna', 'gpt5mini', 'gpt6luna', 'hyimage', 'iasticker', 'qwen37', 'qwen38', 'recraft', 'recraftv2', 'transcrever', 'tts', 'vozbolsonaro', 'vozcapitao', 'vozgoku', 'vozisabela', 'vozlula', 'vozneymar', 'vozsilviosantos', 'blur', 'bolsonaro', 'cadeia', 'contraste', 'espelhar', 'gray', 'inverter', 'naodeagua', 'pixel', 'rip', 'getgroupid', 'off', 'on', 'setmenugif', 'setmenuimage', 'setprefix', 'tema', 'abrir', 'addautoresponder', 'agendarmensagem', 'antiaudio', 'anticall', 'antidocument', 'antievent', 'antigemidao', 'antiimage', 'antilink', 'antilottiesticker', 'antipayment', 'antiproduct', 'antistealth', 'antisticker', 'antistickeraudio', 'antistatusgrupo', 'antivideo', 'autoresponder', 'autosticker', 'ban', 'delete', 'deleteautoresponder', 'exit', 'fechar', 'hidetag', 'legendabv', 'legendasaiu', 'leveling', 'limparchat', 'linkgrupo', 'listautoresponder', 'mute', 'onlyadmin', 'promover', 'rebaixar', 'revelar', 'saldo', 'unmute', 'welcome', 'menu', 'warn', 'unwarn', 'afk', 'setname', 'blockwpp', 'warnreactivate']
CONSULTAS_COMMANDS = ['menu', 'consultas', 'metodoc', 'metodconsultar', 'ping', 'info', 'perfil', 'qrcode', 'validarcpf', 'validarcnpj', 'calcular', 'bug', 'sugestao', 'avalie', 'antilink', 'welcome', 'ban', 'add', 'promover', 'rebaixar', 'grupo', 'abrirgp', 'fechagp', 'linkgp', 'marcar', 'tagall', 'cpf1', 'cpf2', 'cpf3', 'cpf4', 'tel1', 'tel2', 'tel3', 'score', 'nome', 'nome2', 'ip', 'cep', 'parentes', 'beneficios', 'placa1', 'placa2', 'vizinhos', 'email', 'site', 'rg']

CATALOG = [
    {"profile": "akame", "name": "Akame Bot V10", "channel": "whatsapp", "prefix": ".",
     "description": "Base completa: menu de admin e dono, anti-link e proteções, boas-vindas, brincadeiras, logos, downloads, pesquisas e IA.",
     "commands": AKAME_COMMANDS},
    {"profile": "venom", "name": "Venom Base V4", "channel": "whatsapp", "prefix": "!",
     "description": "Base simples e rápida: figurinhas e mídia, comandos de grupo (ban, promover, marcar, abrir/fechar) e menu do dono.",
     "commands": VENOM_COMMANDS},
    {"profile": "lady", "name": "Lady V2", "channel": "whatsapp", "prefix": "#",
     "description": "Base completa de grupos: menu de admin, dono e anime, anti-link e proteções, boas-vindas, brincadeiras, figurinhas e downloads.",
     "commands": LADY_COMMANDS},
    {"profile": "uzumaki", "name": "Uzumaki V2", "channel": "whatsapp", "prefix": "!",
     "description": "Base completa de grupos: menu de admin, dono, premium, anime e logos, anti-link e proteções, boas-vindas, brincadeiras, figurinhas e downloads.",
     "commands": UZUMAKI_COMMANDS},
    {"profile": "sakura", "name": "Sakura Bot", "channel": "whatsapp", "prefix": ".",
     "description": "Base completa de grupos: menu principal, admin, dono e brincadeiras, anti-link e proteções, boas-vindas, antiflood, anti-ligação, figurinhas e downloads.",
     "commands": SAKURA_COMMANDS},
    {"profile": "sakura_v6", "name": "Sakura Bot V6", "channel": "whatsapp", "prefix": "!",
     "description": "Original do M. Scheyot (V6.9.5): menu principal, admin, líder/dono, VIP, figurinhas, logos, downloads, interações, falar em áudio e sakura conversando.",
     "commands": SAKURA_V6_COMMANDS},
    {"profile": "aleatory", "name": "Aleatory Bot", "channel": "whatsapp", "prefix": "!",
     "description": "Base brasileira clássica de grupos: menu principal, admin, dono, premium, efeitos, logos e alteradores, anti-link e proteções, boas-vindas, brincadeiras e downloads.",
     "commands": ALEATORY_COMMANDS},
    {"profile": "takeshi", "name": "Takeshi Bot", "channel": "whatsapp", "prefix": "/",
     "description": "Base brasileira atualizada multifunções: menu principal e admin, anti-link e proteções, boas-vindas, brincadeiras, figurinhas, downloads e IA.",
     "commands": TAKESHI_COMMANDS},
    {"profile": "consultas", "name": "BOT-CONSULTAS", "channel": "whatsapp", "prefix": "!",
     "description": "BOT-CONSULTAS para WhatsApp, com menu próprio e comandos não relacionados a cartão. Consultas externas exigem integração autorizada e controles de privacidade.",
     "commands": CONSULTAS_COMMANDS},
    {"profile": "consultas_telegram", "name": "BOT-CONSULTAS Telegram", "channel": "telegram", "prefix": "!",
     "description": "BOT-CONSULTAS no Telegram, com token BotFather exclusivo, menu próprio e comandos não relacionados a cartão.",
     "commands": CONSULTAS_COMMANDS},
    {"profile": "zapgram", "name": "ZapGram", "channel": "telegram", "prefix": "!",
     "description": "Encaminhador: pega as mensagens de um grupo/canal de origem no Telegram e envia para outros grupos do Telegram e do WhatsApp, com filtros, topo e rodapé.",
     "commands": ["menuEncaminhar", "encaminhar", "origem", "destinos", "ping"]},
]
PROFILES = {item["profile"]: item for item in CATALOG}
TOGGLES = ("antilink", "welcome", "antispam", "interactions")
PAIR_TTL = 160


def normalize_group_peer(peer):
    """ID de grupo canônico: o WhatsApp às vezes entrega o mesmo grupo com
    sufixo de aparelho (120363...:12@g.us) ou sem o domínio; sem normalizar,
    o grupo marcado no painel não casa com o grupo da mensagem e o robô
    fica mudo (foi o que aconteceu com o .menu)."""
    value = str(peer or "").strip()
    if value.endswith("@g.us"):
        core = value[:-5].split(":")[0]
        return core + "@g.us" if re.fullmatch(r"\d{5,30}(?:-\d+)?", core) else value
    if re.fullmatch(r"\d{5,30}(?:-\d+)?", value):
        return value + "@g.us"
    return value


def infer_profile(profile, name="", source_name="", description="", commands=None):
    """Robô antigo/upload pode estar salvo como 'custom' mesmo sendo a base
    Akame/Venom; sem reconhecer, o worker responde o menu genérico e ignora
    o prefixo original (.menu da Akame não respondia)."""
    if profile in ("akame", "venom", "lady", "uzumaki", "sakura", "sakura_v6", "aleatory", "takeshi", "consultas", "consultas_telegram", "zapgram", "telegram"):
        return profile
    haystack = " ".join(str(x or "") for x in (name, source_name, description)).lower()
    cmds = {str(c).lower() for c in (commands or [])}
    # Nome/arquivo manda antes de comando genérico: Uzumaki e Aleatory
    # compartilham menupremium, e Sakura V6 precisa vencer a Sakura atual.
    if "zapgram" in haystack:
        return "zapgram"
    if "takeshi" in haystack:
        return "takeshi"
    if "consultas telegram" in haystack:
        return "consultas_telegram"
    if "consultas" in haystack or "global consultas" in haystack or "skynerd" in haystack:
        return "consultas"
    if ("scheyot" in haystack or "sakura v6" in haystack or "sakura-botv6" in haystack
            or "sakura bot v6" in haystack):
        return "sakura_v6"
    if "sakura" in haystack:
        return "sakura"
    if "uzumaki" in haystack:
        return "uzumaki"
    if "aleatory" in haystack or "manokill" in haystack:
        return "aleatory"
    if "lady" in haystack:
        return "lady"
    if "akame" in haystack:
        return "akame"
    if "venom" in haystack:
        return "venom"
    if "menuencaminhar" in cmds:
        return "zapgram"
    if {"menuadmin", "antilottiesticker", "antistatusgrupo"} & cmds:
        return "takeshi"
    if {"menulider", "menuplay", "infomestre"} & cmds:
        return "sakura_v6"
    if {"modobrincadeira", "linkgp2", "ativargp"} & cmds:
        return "sakura"
    if {"menubrincadeiras", "menufig"} & cmds:
        return "uzumaki"
    if {"efeitosimg", "infocontador"} & cmds:
        return "aleatory"
    if {"menuanime", "tagall", "abrirgp", "fechagp"} & cmds:
        return "lady"
    if {"menudono", "menuadm", "antilinkgp"} & cmds:
        return "akame"
    if {"linkgrupo", "revogarlink", "stickergif"} & cmds:
        return "venom"
    return profile or "custom"


def config_of(c, account_id):
    row = c.execute("SELECT * FROM robot_configs WHERE account_id=?", (account_id,)).fetchone()
    account = c.execute("SELECT name FROM service_accounts WHERE id=?", (account_id,)).fetchone()
    account_name = account[0] if account else ""
    if not row:
        profile = infer_profile("", account_name)
        if profile not in PROFILES:
            profile = "akame"
        return {"profile": profile, "prefix": PROFILES[profile]["prefix"],
                "owner_name": "", "owner_number": "", "bot_number": "", "authorized_admins": [],
                "state": "running", "description": PROFILES[profile]["description"],
                "source_name": "", "settings": {},
                "commands": PROFILES[profile]["commands"],
                **{key: True for key in TOGGLES}}
    data = dict(row)
    try:
        stored_commands = json.loads(data["commands"]) if data.get("commands") else []
    except Exception:
        stored_commands = []
    profile = infer_profile(data.get("profile"), account_name,
                            data.get("source_name"), data.get("description"),
                            stored_commands)
    prefix = data.get("prefix") or PROFILES.get(profile, {}).get("prefix", "!")
    if profile == "akame" and prefix == "!":
        prefix = "."  # prefixo original da Akame (settings.json); "!" era o padrão antigo do painel
    if profile == "lady" and prefix == "!":
        prefix = "#"  # prefixo original da Lady V2 (confing.json)
    if profile in ("consultas", "consultas_telegram") and prefix == "/":
        prefix = "!"  # contas Telegram antigas receberam '/' no cadastro inicial
    try:
        settings = json.loads(data.get("settings") or "{}")
    except Exception:
        settings = {}
    commands = stored_commands
    if profile in PROFILES and (data.get("profile") != profile or not commands):
        commands = PROFILES[profile]["commands"]
    try:
        authorized = json.loads(data.get("authorized_admins") or "[]")
    except Exception:
        authorized = []
    return {"profile": profile,
            "prefix": prefix,
            "authorized_admins": authorized if isinstance(authorized, list) else [],
            "owner_name": data.get("owner_name") or "",
            "owner_number": data.get("owner_number") or "",
            "bot_number": data.get("bot_number") or "",
            "state": data.get("state") or "running",
            "description": data.get("description") or PROFILES.get(profile, {}).get("description", ""),
            "source_name": data.get("source_name") or "", "settings": settings,
            "commands": commands,
            **{key: bool(data[key]) for key in TOGGLES}}


def protected_peers(c, account_id):
    return list(dict.fromkeys(normalize_group_peer(r[0]) for r in c.execute(
        "SELECT peer FROM robot_groups WHERE account_id=? AND protected=1", (account_id,))))


def sanitize_log(message):
    """Terminal do dono: nunca mostrar segredo, código, QR, token ou telefone."""
    text = re.sub(r"\s+", " ", str(message or "")).strip()[:320]
    text = re.sub(r"(?i)(authorization|bearer|token|senha|password|secret|api[_ -]?key)\s*[:=]?\s*\S+", r"\1 [oculto]", text)
    text = re.sub(r"\b\d{5,20}:[A-Za-z0-9_-]{20,}\b", "[token oculto]", text)
    text = re.sub(r"\b[A-Z0-9]{4}-[A-Z0-9]{4}\b", "[código oculto]", text)
    text = re.sub(r"data:image/[^\s]+", "[imagem oculta]", text)
    text = re.sub(r"\b\d{8,15}\b", lambda m: "•••" + m.group(0)[-4:], text)
    text = re.sub(r"\b\d{5,30}@(?:g\.us|c\.us|s\.whatsapp\.net)\b", "[grupo oculto]", text)
    return text


def log_robot(c, account_id, message, level="info"):
    """Grava uma linha do terminal do robô (área master), sem segredos."""
    try:
        clean = sanitize_log(message)
        if not clean:
            return
        level = level if level in ("info", "ok", "warn", "error", "cmd") else "info"
        last = c.execute(
            "SELECT level,message,created FROM robot_logs WHERE account_id=? ORDER BY id DESC LIMIT 1",
            (account_id,)).fetchone()
        now = time.time()
        if last and last["level"] == level and last["message"] == clean and now - (last["created"] or 0) < 20:
            return
        c.execute("INSERT INTO robot_logs(account_id,level,message,created) VALUES(?,?,?,?)",
                  (account_id, level, clean, now))
        c.execute(
            "DELETE FROM robot_logs WHERE account_id=? AND id NOT IN "
            "(SELECT id FROM robot_logs WHERE account_id=? ORDER BY id DESC LIMIT 300)",
            (account_id, account_id))
    except Exception:
        pass  # terminal nunca pode derrubar o robô


def robot_logs(c, account_id, limit=80):
    try:
        rows = c.execute(
            "SELECT level,message,created FROM robot_logs WHERE account_id=? ORDER BY id DESC LIMIT ?",
            (account_id, limit)).fetchall()
    except Exception:
        return []
    return [{"level": r["level"], "message": r["message"], "created": r["created"]}
            for r in reversed(rows)]


def worker_robot(c, account_id):
    """Configuração que o worker recebe: interruptores + grupos protegidos.

    Robô de cliente com plano vencido/suspenso chega pausado ao worker,
    mesmo sem o cliente abrir a área dele. Robô do Master não muda."""
    row = c.execute("SELECT name FROM service_accounts WHERE id=?", (account_id,)).fetchone()
    cfg = config_of(c, account_id)
    if cfg.get("state") == "maintenance":
        # Manutenção: continua conectado, mas o worker recebe pausado e
        # não responde nos grupos até o dono tocar Voltar a ligar.
        cfg = {**cfg, "state": "paused", "maintenance": True}
    try:
        from .robot_client import subscription_allows
        if not subscription_allows(c, account_id):
            cfg = {**cfg, "state": "paused", "subscription_suspended": True}
    except Exception:
        pass
    return {**cfg, "name": row[0] if row else "",
            "groups": protected_peers(c, account_id)}


def _robot(c, account_id):
    row = c.execute(
        "SELECT * FROM service_accounts WHERE id=? AND purpose='robots'", (account_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Robô não encontrado")
    return dict(row)


def _public(c, row):
    # Worker manda sinal de vida a cada poucos segundos: 35s sem sinal já é
    # "desconectado" na tela (antes eram 90s de status mentiroso). QR/código
    # já emitidos continuam visíveis por até 90s pra não sumirem num soluço.
    worker_age = time.time() - (row.get("updated") or 0)
    online = worker_age < 35
    fresh = worker_age < 90
    cfg_state = config_of(c, row["id"])["state"]
    status = cfg_state if cfg_state in ("paused", "stopped", "maintenance") else (row["status"] if online else "offline")
    qr = row.get("qr") or ""
    if not fresh or row["status"] != "qr_required" or time.time() - (row.get("qr_created") or 0) > 45:
        qr = ""
    pair = row.get("pair_code") or ""
    if not fresh or row["status"] != "code_required" or time.time() - (row.get("pair_created") or 0) > PAIR_TTL:
        pair = ""
    pending = c.execute(
        "SELECT action,created FROM account_commands WHERE account_id=? "
        "AND action IN ('connect','pair') AND status IN ('pending','processing') "
        "ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
    groups = c.execute(
        "SELECT count(*) total,coalesce(sum(protected),0) protected FROM robot_groups WHERE account_id=?",
        (row["id"],)).fetchone()
    known = c.execute(
        "SELECT count(*) FROM marketing_groups WHERE account_id=? AND available=1",
        (row["id"],)).fetchone()[0]
    return {
        "id": row["id"], "name": row["name"], "channel": row["channel"],
        "status": status, "identity": row.get("identity") or "",
        "detail": row.get("detail") or "", "worker_online": online,
        "worker_age": round(worker_age),
        "pending": ({"action": pending["action"],
                     "age": round(time.time() - pending["created"])} if pending else None),
        "qr": qr, "qr_expires": (row.get("qr_created") or 0) + 45 if qr else 0,
        "pair_code": pair,
        "pair_expires": (row.get("pair_created") or 0) + PAIR_TTL if pair else 0,
        "config": config_of(c, row["id"]),
        "groups_known": known, "groups_protected": int(groups["protected"]),
        "logs": robot_logs(c, row["id"]),
    }


class NewRobot(BaseModel):
    profile: Literal["akame", "venom", "lady", "uzumaki", "sakura", "sakura_v6", "aleatory", "takeshi", "consultas", "consultas_telegram", "zapgram"]
    name: str = Field(default="", max_length=80)
    token: str = Field(default="", max_length=200)


class SwitchRobot(BaseModel):
    profile: Literal["akame", "venom", "lady", "uzumaki", "sakura", "sakura_v6", "aleatory", "takeshi", "consultas", "consultas_telegram"]
    name: str = Field(default="", max_length=80)


class DeleteRobot(BaseModel):
    confirm_name: str = Field(default="", max_length=80)


class RobotAction(BaseModel):
    action: Literal["connect", "pair", "refresh", "disconnect", "reset", "groups",
                    "restart", "pause", "resume", "stop", "maintenance"]
    phone: str = Field(default="", max_length=20)


class RobotConfig(BaseModel):
    antilink: bool | None = None
    welcome: bool | None = None
    antispam: bool | None = None
    interactions: bool | None = None
    name: str | None = Field(default=None, max_length=80)
    prefix: str | None = Field(default=None, max_length=3)
    owner_name: str | None = Field(default=None, max_length=80)
    owner_number: str | None = Field(default=None, max_length=20)
    bot_number: str | None = Field(default=None, max_length=20)
    authorized_admins: list[dict] | None = Field(default=None, max_length=20)
    zapgram: dict | None = None


class RobotGroups(BaseModel):
    peers: list[str] = Field(default_factory=list, max_length=2000)

def clean_zapgram(c, raw):
    """Configuração do encaminhador ZapGram, validada no servidor."""
    raw = raw if isinstance(raw, dict) else {}
    def tg(value):
        value = str(value or "").strip()
        return value if re.fullmatch(r"-\d{5,20}", value) else ""
    def words(value):
        if isinstance(value, str):
            value = re.split(r"[,\n;]", value)
        return [str(x).strip()[:60] for x in (value or []) if str(x).strip()][:30]
    wa_id = int(raw.get("whatsapp_account_id") or 0)
    if wa_id and not c.execute(
            "SELECT 1 FROM service_accounts WHERE id=? AND channel='whatsapp' AND purpose='robots'",
            (wa_id,)).fetchone():
        raise HTTPException(422, "Escolha um robô de WhatsApp da lista para enviar aos grupos.")
    return {
        "source": tg(raw.get("source")),
        "telegram_dests": list(dict.fromkeys(filter(None, (tg(x) for x in raw.get("telegram_dests") or []))))[:50],
        "whatsapp_account_id": wa_id,
        "whatsapp_dests": list(dict.fromkeys(
            normalize_group_peer(x) for x in (raw.get("whatsapp_dests") or [])
            if re.fullmatch(r"\d{5,30}(?:-\d+)?@g\.us", normalize_group_peer(x))))[:50],
        "keywords": words(raw.get("keywords")),
        "block_keywords": words(raw.get("block_keywords")),
        "block_links": bool(raw.get("block_links")),
        "header": str(raw.get("header") or "")[:500],
        "footer": str(raw.get("footer") or "")[:500],
    }


def clean_authorized_admins(raw):
    """Admins autorizados pelo master (cliente do aluguel): nome + número.
    Sem senha e sem login: o número é a identidade no grupo. Remover a
    linha no painel revoga o acesso na hora."""
    out, seen = [], set()
    for item in raw or []:
        if not isinstance(item, dict):
            raise HTTPException(422, "Admin autorizado inválido. Use nome e número com DDI e DDD.")
        digits = re.sub(r"\D", "", str(item.get("number") or ""))
        if not re.fullmatch(r"[1-9]\d{9,14}", digits):
            raise HTTPException(422, "Digite o número do admin autorizado com DDI e DDD. Ex.: 5562999998888")
        if digits in seen:
            continue
        seen.add(digits)
        out.append({"name": str(item.get("name") or "").strip()[:80], "number": digits})
    return out[:20]


# --- Arquivos seguros do bot (só Master) ---------------------------------
# Lista permitida: textos/configurações que o dono pode ver e ajustar sem
# depender de IA. Nunca token, sessão, credencial ou pasta crua da base.
BOT_FILES = [
    ("boas-vindas", "boas-vindas.txt", "Boas-vindas", "Texto de boas-vindas do grupo", True),
    ("despedida", "despedida.txt", "Despedida", "Texto quando alguém sai do grupo", True),
    ("regras", "regras.txt", "Regras do grupo", "Regras mostradas pelo robô", True),
    ("respostas", "respostas.txt", "Respostas editáveis", "Respostas e avisos do robô", True),
    ("menu-extra", "menu-extra.txt", "Menu extra", "Texto extra do menu, sem mudar comandos originais", True),
    ("configuracao", "configuracao.txt", "Configuração", "Resumo seguro da configuração (só ver)", False),
    ("comandos", "comandos-originais.txt", "Comandos originais", "Comandos originais deste robô (só ver)", False),
]
BOT_FILE_KEYS = {item[0]: item for item in BOT_FILES}
SECRET_LINE = re.compile(r"(?i)(token|senha|password|secret|api[_ -]?key|credencial|session|sess[aã]o)\s*[:=]")


def clean_bot_text(content):
    text = str(content or "")[:20000]
    lines = []
    for line in text.splitlines():
        if SECRET_LINE.search(line) or re.search(r"\b\d{5,20}:[A-Za-z0-9_-]{20,}\b", line):
            lines.append("[linha oculta por segurança]")
        else:
            lines.append(line)
    return "\n".join(lines).strip("\n")


def bot_texts(cfg):
    settings = cfg.get("settings") if isinstance(cfg.get("settings"), dict) else {}
    texts = settings.get("texts") if isinstance(settings.get("texts"), dict) else {}
    return {key: clean_bot_text(texts.get(key, "")) for key, *_ in BOT_FILES}


def bot_file_content(c, account_id, key):
    row = _robot(c, account_id)
    cfg = config_of(c, account_id)
    if key == "comandos":
        prefix = cfg.get("prefix") or "!"
        return "\n".join(prefix + str(cmd) for cmd in cfg.get("commands") or [])
    if key == "configuracao":
        lines = [
            "Robô: " + str(row["name"]),
            "Modelo: " + str(cfg.get("profile") or ""),
            "Canal: " + str(row["channel"]),
            "Prefixo: " + str(cfg.get("prefix") or ""),
            "Nome do dono: " + str(cfg.get("owner_name") or ""),
            "Descrição: " + str(cfg.get("description") or ""),
            "Estado: " + str(cfg.get("state") or "running"),
        ]
        for toggle in TOGGLES:
            lines.append(toggle + ": " + ("ligado" if cfg.get(toggle) else "desligado"))
        lines.append("Grupos protegidos: " + str(len(protected_peers(c, account_id))))
        lines.append("")
        lines.append("Números, token, sessão e credenciais nunca aparecem aqui.")
        return "\n".join(lines)
    return bot_texts(cfg).get(key, "")


def save_bot_text(c, account_id, key, content, note):
    cfg = config_of(c, account_id)
    settings = dict(cfg.get("settings") or {})
    texts = dict(settings.get("texts") or {})
    previous = clean_bot_text(texts.get(key, ""))
    c.execute(
        "INSERT INTO robot_file_versions(account_id,file_key,content,created,note) VALUES(?,?,?,?,?)",
        (account_id, key, previous, time.time(), note))
    c.execute(
        "DELETE FROM robot_file_versions WHERE account_id=? AND file_key=? AND id NOT IN "
        "(SELECT id FROM robot_file_versions WHERE account_id=? AND file_key=? ORDER BY id DESC LIMIT 20)",
        (account_id, key, account_id, key))
    texts[key] = clean_bot_text(content)
    settings["texts"] = texts
    c.execute(
        "INSERT INTO robot_configs(account_id,profile,settings,updated) VALUES(?,?,?,?) "
        "ON CONFLICT(account_id) DO UPDATE SET settings=excluded.settings,updated=excluded.updated",
        (account_id, cfg["profile"], json.dumps(settings), time.time()))
    return texts[key]


class BotFile(BaseModel):
    content: str = Field(default="", max_length=20000)



def register(app, admin, worker):
    ui = APIRouter(prefix="/api/robots", dependencies=[Depends(admin)])
    internal = APIRouter(prefix="/internal/accounts", dependencies=[Depends(worker)])

    @ui.get("")
    def listing():
        with db() as c:
            rows = c.execute(
                "SELECT * FROM service_accounts WHERE purpose='robots' ORDER BY id").fetchall()
            return {"catalog": CATALOG, "robots": [_public(c, dict(r)) for r in rows]}

    @ui.post("")
    def create(body: NewRobot, session=Depends(admin)):
        item = PROFILES[body.profile]
        channel = item["channel"]
        token = body.token.strip()
        if channel == "telegram" and not re.fullmatch(r"\d{5,20}:[A-Za-z0-9_-]{20,150}", token):
            raise HTTPException(422, "Token do BotFather inválido. Crie um bot só para os grupos e cole o token dele.")
        with db() as c:
            if c.execute("SELECT count(*) FROM service_accounts").fetchone()[0] >= 20:
                raise HTTPException(409, "Limite de 20 contas neste servidor")
            if channel == "telegram":
                existing = [r[0] for r in c.execute(
                    "SELECT token FROM service_accounts WHERE channel='telegram' AND token!=''")]
                primary = c.execute(
                    "SELECT value FROM settings WHERE key='telegram_token'").fetchone()
                if primary and primary[0]:
                    existing.append(primary[0])
                if any(decrypt(saved) == token for saved in existing):
                    raise HTTPException(409, "Este bot já está em uso. Crie um bot exclusivo para os grupos.")
            name = body.name.strip() or item["name"]
            account_id = c.execute(
                "INSERT INTO service_accounts(name,channel,purpose,attendance,marketing,token) VALUES(?,?,'robots',0,0,?)",
                (name, channel, encrypt(token) if token else "")).lastrowid
            c.execute(
                "INSERT INTO robot_configs(account_id,profile,prefix,updated) VALUES(?,?,?,?)",
                (account_id, body.profile, item.get("prefix", "!"), time.time()))
            log_robot(c, account_id, f"Robô {name} criado na área master. Aguardando conectar.", "ok")
            audit(c, str(session["admin_id"]), "robot_created", account_id)
            return _public(c, _robot(c, account_id))

    @ui.post("/{account_id}/switch")
    def switch(account_id: int, body: SwitchRobot, session=Depends(admin)):
        """Trocar o robô sem desconectar: a sessão do WhatsApp mora na conta
        (account_id), não no perfil. Trocar só o perfil/prefixo/comandos
        mantém o mesmo número conectado, os grupos marcados, dono, admins
        autorizados e interruptores — o worker relê a configuração em
        poucos segundos e já responde com os menus do robô novo, sem QR
        nem código de novo."""
        item = PROFILES[body.profile]
        with db() as c:
            row = _robot(c, account_id)
            if row["channel"] != "whatsapp":
                raise HTTPException(409, "Trocar sem desconectar é só entre robôs de WhatsApp, no mesmo número.")
            current = config_of(c, account_id)
            if current["profile"] == body.profile:
                return _public(c, row)
            name = body.name.strip() or item["name"]
            c.execute("UPDATE service_accounts SET name=? WHERE id=?", (name, account_id))
            c.execute(
                "INSERT INTO robot_configs(account_id,profile,prefix,description,commands,source_name,updated) "
                "VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(account_id) DO UPDATE SET profile=excluded.profile,prefix=excluded.prefix,"
                "description=excluded.description,commands=excluded.commands,source_name='',updated=excluded.updated",
                (account_id, body.profile, item.get("prefix", "!"), item["description"],
                 json.dumps(item["commands"]), "", time.time()))
            log_robot(c, account_id,
                      f"Dono trocou o robô para {item['name']} no mesmo número, sem desconectar. "
                      f"Menu no grupo: {item.get('prefix', '!')}menu", "ok")
            audit(c, str(session["admin_id"]), "robot_switch", f"{account_id}:{body.profile}")
            return _public(c, _robot(c, account_id))

    @ui.post("/{account_id}/delete")
    def delete_robot(account_id: int, body: DeleteRobot, session=Depends(admin)):
        """Gerenciar robôs: apaga só o robô salvo escolhido.

        Exige digitar o nome exato e estar parado/desconectado. O catálogo
        de modelos continua; atendimento, Marketing, volume e sessões dos
        outros robôs não são tocados. O supervisor encerra o worker desta
        conta e limpa só a pasta de sessão dela (accounts/<id>)."""
        with db() as c:
            row = _robot(c, account_id)
            if body.confirm_name.strip().casefold() != row["name"].strip().casefold():
                raise HTTPException(422, f"Para apagar, digite o nome exato do robô: {row['name']}")
            current = config_of(c, account_id)
            fresh = time.time() - (row.get("updated") or 0) < 35
            if fresh and row.get("status") in ("connected", "qr_required", "code_required", "starting"):
                raise HTTPException(409, "Este robô está online/conectando. Toque Parar ou Desconectar primeiro, espere ficar desconectado e só depois apague.")
            pending = c.execute(
                "SELECT 1 FROM account_commands WHERE account_id=? "
                "AND status IN ('pending','processing') AND created>? LIMIT 1",
                (account_id, time.time() - 180)).fetchone()
            if pending:
                raise HTTPException(409, "Tem uma ação deste robô ainda em andamento. Espere terminar, confira se está desconectado e tente apagar de novo.")
            # ZapGram usando este número: não quebrar o encaminhamento em silêncio.
            for other in c.execute(
                    "SELECT rc.account_id,rc.settings,sa.name FROM robot_configs rc "
                    "JOIN service_accounts sa ON sa.id=rc.account_id "
                    "WHERE rc.account_id!=? AND sa.purpose='robots'", (account_id,)):
                try:
                    settings = json.loads(other["settings"] or "{}")
                except Exception:
                    settings = {}
                zap = settings.get("zapgram") if isinstance(settings, dict) else {}
                if isinstance(zap, dict) and int(zap.get("whatsapp_account_id") or 0) == account_id:
                    raise HTTPException(409, f"O ZapGram ({other['name']}) usa este robô para enviar ao WhatsApp. Troque o robô de envio no ZapGram antes de apagar este.")
            tables = {r[0] for r in c.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if "marketing_deliveries" in tables:
                c.execute("DELETE FROM marketing_deliveries WHERE account_id=? OR group_id IN "
                          "(SELECT id FROM marketing_groups WHERE account_id=?)",
                          (account_id, account_id))
            for table, where in (
                    ("campaign_runs", "account_id=?"),
                    ("marketing_account_clock", "account_id=?"),
                    ("outbox", "connection_id=?"),
                    ("account_commands", "account_id=?"),
                    ("marketing_groups", "account_id=?"),
                    ("robot_groups", "account_id=?"),
                    ("robot_ownership", "account_id=?"),
                    ("robot_logs", "account_id=?"),
                    ("robot_file_versions", "account_id=?"),
                    ("robot_configs", "account_id=?")):
                if table in tables:
                    c.execute(f"DELETE FROM {table} WHERE {where}", (account_id,))
            deleted = c.execute(
                "DELETE FROM service_accounts WHERE id=? AND purpose='robots'",
                (account_id,)).rowcount
            if not deleted:
                raise HTTPException(404, "Robô não encontrado")
            audit(c, str(session["admin_id"]), "robot_deleted",
                  f"{account_id}:{current['profile']}:{row['name']}")
            deleted_name, deleted_profile = row["name"], current["profile"]
        # Depois do banco confirmar: limpa só a pasta de sessão deste robô.
        # O supervisor também encerra o worker dele e repete a limpeza se algum
        # arquivo for recriado; volume, atendimento e outros robôs não são tocados.
        session_cleaned = False
        try:
            from .config import DATA
            accounts_dir = (DATA / "accounts").resolve()
            target = (accounts_dir / str(account_id)).resolve()
            if target.parent == accounts_dir and target.exists():
                shutil.rmtree(target)
                session_cleaned = True
        except Exception:
            session_cleaned = False
        return {"ok": True, "deleted_id": account_id, "name": deleted_name,
                "profile": deleted_profile, "catalog": len(CATALOG),
                "session_cleaned": session_cleaned}

    @ui.post("/{account_id}/action")
    def action(account_id: int, body: RobotAction, session=Depends(admin)):
        with db() as c:
            row = _robot(c, account_id)
            if body.action == "pair":
                if row["channel"] != "whatsapp":
                    raise HTTPException(409, "Código de pareamento é só para WhatsApp")
                phone = re.sub(r"\D", "", body.phone)
                if not re.fullmatch(r"[1-9]\d{9,14}", phone):
                    raise HTTPException(422, "Digite o número do robô com DDI e DDD. Ex.: 5562999998888")
            else:
                phone = ""
            if body.action in ("disconnect", "reset", "stop"):
                c.execute(
                    "UPDATE service_accounts SET enabled=0,qr='',pair_code='' WHERE id=?", (account_id,))
            elif body.action in ("pause", "maintenance"):
                pass  # continua conectado, só para de agir nos grupos
            elif body.action != "groups":
                c.execute("UPDATE service_accounts SET enabled=1 WHERE id=?", (account_id,))
            new_state = {"pause": "paused", "maintenance": "maintenance", "stop": "stopped", "disconnect": "stopped",
                         "reset": "stopped", "resume": "running", "restart": "running",
                         "connect": "running", "pair": "running"}.get(body.action)
            if new_state:
                c.execute(
                    "INSERT INTO robot_configs(account_id,state,updated) VALUES(?,?,?) "
                    "ON CONFLICT(account_id) DO UPDATE SET state=excluded.state,updated=excluded.updated",
                    (account_id, new_state, time.time()))
            # Clique em QR/código nunca é ignorado: comando antigo pendente
            # do mesmo tipo é substituído pelo novo (antes, repetir o clique
            # em até 120s não fazia nada e parecia que o botão não funcionava).
            if body.action in ("connect", "pair"):
                # Clique novo substitui qualquer pedido de conexão pendente
                # (QR cancela código e vice-versa, sem fila confusa).
                hung = c.execute(
                    "SELECT 1 FROM account_commands WHERE account_id=? "
                    "AND action IN ('connect','pair') "
                    "AND status IN ('pending','processing') AND created<?",
                    (account_id, time.time() - 45)).fetchone()
                c.execute(
                    "UPDATE account_commands SET status='failed',message='Substituído por novo clique' "
                    "WHERE account_id=? AND action IN ('connect','pair') AND status='pending'",
                    (account_id,))
                # Worker sem sinal de vida OU com pedido pendurado há mais de
                # 45s (processo travado gerando): reinicia pelo supervisor,
                # senão a tela fica em "Gerando…" para sempre.
                if hung or time.time() - (row.get("updated") or 0) > 90:
                    c.execute(
                        "UPDATE service_accounts SET worker_epoch=worker_epoch+1 WHERE id=?",
                        (account_id,))
                # Status claro na hora do clique (sem QR/código velho na tela),
                # a menos que já esteja conectado.
                if not (row["status"] == "connected"
                        and time.time() - (row.get("updated") or 0) < 35):
                    c.execute(
                        "UPDATE service_accounts SET status='starting',qr='',pair_code='',"
                        "detail=? WHERE id=?",
                        ("Gerando o código de pareamento…" if body.action == "pair"
                         else "Gerando o QR Code…", account_id))
            worker_action = "pause" if body.action == "maintenance" else body.action
            if body.action in ("connect", "pair") or not c.execute(
                    "SELECT 1 FROM account_commands WHERE account_id=? AND action=? AND status IN ('pending','processing') AND created>?",
                    (account_id, worker_action, time.time() - 120)).fetchone():
                c.execute(
                    "INSERT INTO account_commands(account_id,action,created,phone) VALUES(?,?,?,?)",
                    (account_id, worker_action, time.time(), phone))
            labels = {"connect": "Dono tocou Ligar/QR Code: ligando o robô…",
                      "pair": "Dono pediu código de pareamento: ligando o robô…",
                      "refresh": "Dono pediu atualizar a conexão.",
                      "disconnect": "Dono desconectou o robô.",
                      "reset": "Dono apagou a sessão do robô.",
                      "groups": "Dono pediu atualizar a lista de grupos.",
                      "restart": "Dono tocou Reiniciar: reiniciando o robô…",
                      "pause": "Dono tocou Pausar: robô pausado, continua conectado.",
                      "resume": "Dono tocou Ligar: robô retomado.",
                      "stop": "Dono tocou Parar: robô parado, sessão preservada.",
                      "maintenance": "Dono colocou em manutenção: conectado, sem responder nos grupos."}
            log_robot(c, account_id, labels.get(body.action, "Ação do dono: " + body.action),
                      "warn" if body.action in ("pause", "stop", "disconnect", "reset", "maintenance") else "info")
            audit(c, str(session["admin_id"]), "robot_" + body.action, account_id)
            return {"ok": True}

    @ui.put("/{account_id}/config")
    def save_config(account_id: int, body: RobotConfig, session=Depends(admin)):
        with db() as c:
            row = _robot(c, account_id)
            current = config_of(c, account_id)
            for key in TOGGLES:
                value = getattr(body, key)
                if value is not None:
                    current[key] = value
            if body.prefix is not None:
                prefix = body.prefix.strip()
                if not re.fullmatch(r"[^\s\w]{1,3}", prefix):
                    raise HTTPException(422, "Prefixo inválido. Use de 1 a 3 sinais, ex.: ! ou / ou .")
                current["prefix"] = prefix
            for field, label in (("owner_number", "número do dono"), ("bot_number", "número do robô")):
                value = getattr(body, field)
                if value is not None:
                    digits = re.sub(r"\D", "", value)
                    if digits and not re.fullmatch(r"[1-9]\d{9,14}", digits):
                        raise HTTPException(422, f"Digite o {label} com DDI e DDD. Ex.: 5562999998888")
                    current[field] = digits
            if body.authorized_admins is not None:
                current["authorized_admins"] = clean_authorized_admins(body.authorized_admins)
            if body.owner_name is not None:
                current["owner_name"] = body.owner_name.strip()
            if body.zapgram is not None:
                if current["profile"] != "zapgram":
                    raise HTTPException(409, "Encaminhamento é só do robô ZapGram")
                settings = dict(current.get("settings") or {})
                settings["zapgram"] = clean_zapgram(c, body.zapgram)
                current["settings"] = settings
            if body.name is not None:
                name = body.name.strip()
                if not name:
                    raise HTTPException(422, "Digite o nome do robô")
                c.execute("UPDATE service_accounts SET name=? WHERE id=?", (name, account_id))
            c.execute(
                "INSERT INTO robot_configs(account_id,profile,antilink,welcome,antispam,interactions,"
                "prefix,owner_name,owner_number,bot_number,authorized_admins,state,description,source_name,settings,updated) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(account_id) DO UPDATE SET antilink=excluded.antilink,welcome=excluded.welcome,"
                "antispam=excluded.antispam,interactions=excluded.interactions,prefix=excluded.prefix,"
                "owner_name=excluded.owner_name,owner_number=excluded.owner_number,bot_number=excluded.bot_number,authorized_admins=excluded.authorized_admins,settings=excluded.settings,updated=excluded.updated",
                (account_id, current["profile"], int(current["antilink"]), int(current["welcome"]),
                 int(current["antispam"]), int(current["interactions"]), current["prefix"],
                 current["owner_name"], current["owner_number"], current["bot_number"],
                 json.dumps(current.get("authorized_admins") or []), current["state"],
                 current["description"], current["source_name"],
                 json.dumps(current.get("settings") or {}), time.time()))
            log_robot(c, account_id, "Configuração salva pelo dono (nome/prefixo/interruptores). Já vale no grupo.", "ok")
            audit(c, str(session["admin_id"]), "robot_config", account_id)
            return {"ok": True, "name": body.name.strip() if body.name else row["name"],
                    "config": config_of(c, account_id)}

    @ui.get("/{account_id}/groups")
    def groups(account_id: int):
        with db() as c:
            _robot(c, account_id)
            protected = {normalize_group_peer(peer) for peer in protected_peers(c, account_id)}
            rows = c.execute(
                "SELECT peer,name,available,kind FROM marketing_groups WHERE account_id=? ORDER BY name",
                (account_id,)).fetchall()
            return [{"peer": r["peer"], "name": r["name"], "available": bool(r["available"]),
                     "kind": r["kind"],
                     "protected": normalize_group_peer(r["peer"]) in protected} for r in rows]

    @ui.put("/{account_id}/groups")
    def save_groups(account_id: int, body: RobotGroups, session=Depends(admin)):
        with db() as c:
            row = _robot(c, account_id)
            known = {normalize_group_peer(r[0]): r[0] for r in c.execute(
                "SELECT peer FROM marketing_groups WHERE account_id=?", (account_id,))}
            chosen = [known[normalize_group_peer(peer)]
                      for peer in dict.fromkeys(body.peers)
                      if normalize_group_peer(peer) in known]
            c.execute("UPDATE robot_groups SET protected=0,updated=? WHERE account_id=?",
                      (time.time(), account_id))
            for peer in chosen:
                c.execute(
                    "INSERT INTO robot_groups(account_id,peer,protected,updated) VALUES(?,?,1,?) "
                    "ON CONFLICT(account_id,peer) DO UPDATE SET protected=1,updated=excluded.updated",
                    (account_id, peer, time.time()))
            log_robot(c, account_id, f"Grupos protegidos atualizados: {len(chosen)} grupo(s) marcado(s).", "ok")
            audit(c, str(session["admin_id"]), "robot_groups", f"{account_id}:{len(chosen)}")
            return {"ok": True, "protected": len(chosen), "channel": row["channel"]}


    @ui.get("/{account_id}/files")
    def bot_files(account_id: int, q: str = ""):
        with db() as c:
            _robot(c, account_id)
            query = q.strip().lower()
            items = []
            for key, filename, label, hint, editable in BOT_FILES:
                content = bot_file_content(c, account_id, key)
                if query and query not in (filename + " " + label + " " + content).lower():
                    continue
                versions = c.execute(
                    "SELECT count(*) FROM robot_file_versions WHERE account_id=? AND file_key=?",
                    (account_id, key)).fetchone()[0]
                items.append({"key": key, "filename": filename, "label": label,
                              "hint": hint, "editable": editable,
                              "size": len(content), "versions": int(versions)})
            return {"files": items}

    @ui.get("/{account_id}/files/{key}")
    def bot_file(account_id: int, key: str):
        if key not in BOT_FILE_KEYS:
            raise HTTPException(404, "Arquivo não permitido")
        with db() as c:
            _robot(c, account_id)
            _, filename, label, hint, editable = BOT_FILE_KEYS[key]
            versions = [{"id": r["id"], "created": r["created"], "note": r["note"],
                         "size": len(r["content"] or "")}
                        for r in c.execute(
                            "SELECT id,created,note,content FROM robot_file_versions "
                            "WHERE account_id=? AND file_key=? ORDER BY id DESC LIMIT 20",
                            (account_id, key))]
            return {"key": key, "filename": filename, "label": label, "hint": hint,
                    "editable": editable,
                    "content": bot_file_content(c, account_id, key),
                    "versions": versions}

    @ui.put("/{account_id}/files/{key}")
    def save_bot_file(account_id: int, key: str, body: BotFile, session=Depends(admin)):
        if key not in BOT_FILE_KEYS or not BOT_FILE_KEYS[key][4]:
            raise HTTPException(403, "Este arquivo é só para ver. Comandos originais não são editados aqui.")
        with db() as c:
            _robot(c, account_id)
            saved = save_bot_text(c, account_id, key, body.content,
                                  "Backup automático antes de salvar")
            log_robot(c, account_id, "Arquivo " + BOT_FILE_KEYS[key][1] + " salvo pelo dono, com backup.", "ok")
            audit(c, str(session["admin_id"]), "robot_file_save", f"{account_id}:{key}")
            return {"ok": True, "key": key, "content": saved}

    @ui.post("/{account_id}/files/{key}/restore/{version_id}")
    def restore_bot_file(account_id: int, key: str, version_id: int, session=Depends(admin)):
        if key not in BOT_FILE_KEYS or not BOT_FILE_KEYS[key][4]:
            raise HTTPException(403, "Este arquivo é só para ver.")
        with db() as c:
            _robot(c, account_id)
            version = c.execute(
                "SELECT content FROM robot_file_versions WHERE id=? AND account_id=? AND file_key=?",
                (version_id, account_id, key)).fetchone()
            if not version:
                raise HTTPException(404, "Versão não encontrada")
            saved = save_bot_text(c, account_id, key, version["content"],
                                  "Backup automático antes de restaurar")
            log_robot(c, account_id, "Arquivo " + BOT_FILE_KEYS[key][1] + " restaurado pelo dono.", "ok")
            audit(c, str(session["admin_id"]), "robot_file_restore", f"{account_id}:{key}:{version_id}")
            return {"ok": True, "key": key, "content": saved}

    @ui.get("/{account_id}/export")
    def export_bot(account_id: int, session=Depends(admin)):
        """Exporta o bot em ZIP seguro: sem token, sessão ou credencial."""
        with db() as c:
            row = _robot(c, account_id)
            cfg = config_of(c, account_id)
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("LEIA-ME.txt",
                            "Exportação segura do robô " + str(row["name"]) + " (Shelby Systems).\n"
                            "Não contém token, sessão, senha ou credencial.\n"
                            "Comandos são os originais do modelo; textos editáveis vão em arquivos separados.\n")
                zf.writestr("identificacao.json", json.dumps({
                    "nome": row["name"], "modelo": cfg.get("profile"),
                    "canal": row["channel"], "prefixo": cfg.get("prefix"),
                    "nome_do_dono": cfg.get("owner_name") or "",
                    "descricao": cfg.get("description") or "",
                    "estado": cfg.get("state") or "running",
                    "interruptores": {key: bool(cfg.get(key)) for key in TOGGLES},
                    "grupos_protegidos": len(protected_peers(c, account_id)),
                    "exportado_em": time.strftime("%Y-%m-%d %H:%M:%S"),
                }, ensure_ascii=False, indent=2))
                for key, filename, _label, _hint, _editable in BOT_FILES:
                    zf.writestr(filename, bot_file_content(c, account_id, key))
            audit(c, str(session["admin_id"]), "robot_export", account_id)
            safe = re.sub(r"[^A-Za-z0-9_-]+", "-", str(row["name"])).strip("-") or "robo"
            return Response(
                content=buffer.getvalue(), media_type="application/zip",
                headers={"Content-Disposition": f'attachment; filename="shelby-{safe}.zip"'})


    @internal.post("/{account_id}/robot-log")
    def worker_log(account_id: int, body: dict):
        with db() as c:
            _robot(c, account_id)
            items = body.get("logs") if isinstance(body.get("logs"), list) else [body]
            for item in items[:20]:
                if isinstance(item, dict):
                    log_robot(c, account_id, item.get("message", ""), str(item.get("level", "info")))
            return {"ok": True}

    @ui.post("/upload")
    async def upload(file: UploadFile = File(...), token: str = Form(""),
                     session=Depends(admin)):
        """Área master: sobe o arquivo do robô, o sistema identifica canal e
        funções e monta a configuração. O código enviado NUNCA é executado:
        só a estrutura e palavras-chave são lidas, com limites rígidos."""
        raw = await file.read(101 * 1024 * 1024)
        if len(raw) > 100 * 1024 * 1024:
            raise HTTPException(422, "Arquivo maior que 100 MB")
        try:
            archive = zipfile.ZipFile(io.BytesIO(raw))
            infos = archive.infolist()
        except zipfile.BadZipFile:
            raise HTTPException(422, "Envie o robô em arquivo ZIP")
        if len(infos) > 5000:
            raise HTTPException(422, "ZIP com arquivos demais")
        names = [i.filename for i in infos if not i.is_dir()]
        text = " ".join(names).lower()
        scanned = 0
        bot_name = ""
        for info in infos:
            low = info.filename.lower()
            if scanned > 2 * 1024 * 1024:
                break
            if info.file_size > 256 * 1024 or not low.endswith(
                    (".js", ".json", ".py", ".txt", ".md")):
                continue
            if "node_modules/" in low:
                continue
            try:
                chunk = archive.read(info)[:256 * 1024].decode("utf-8", "ignore")
            except Exception:
                continue
            scanned += len(chunk)
            text += " " + chunk.lower()
            if low.endswith("package.json") and not bot_name:
                try:
                    bot_name = str(json.loads(chunk).get("name") or "")[:60]
                except Exception:
                    pass
        telegram_marks = ("telegraf", "python-telegram-bot", "botfather", "aiogram",
                          "telegram-bot", "node-telegram")
        whatsapp_marks = ("baileys", "wppconnect", "whatsapp-web", "venom-bot",
                          "whatsapp", "@g.us")
        channel = ("telegram" if sum(m in text for m in telegram_marks)
                   > sum(m in text for m in whatsapp_marks) else "whatsapp")
        token = token.strip()
        if channel == "telegram" and not re.fullmatch(r"\d{5,20}:[A-Za-z0-9_-]{20,150}", token):
            raise HTTPException(422, "Identifiquei um robô de Telegram. Cole o token do "
                                     "BotFather no campo abaixo do arquivo e envie de novo.")
        toggles = {
            "antilink": any(m in text for m in ("antilink", "anti-link", "anti_link")),
            "welcome": any(m in text for m in ("boasvindas", "boas-vindas", "welcome", "bem-vindo")),
            "antispam": any(m in text for m in ("antispam", "anti-spam", "anti_flood", "antiflood")),
            "interactions": any(m in text for m in ("intera", "figurinha", "sticker", "menu")),
        }
        if not any(toggles.values()):
            toggles = {key: True for key in TOGGLES}
        source = (file.filename or "robo.zip")[:120]
        if not bot_name:
            stem = re.sub(r"\.(zip|rar|7z)$", "", source, flags=re.I)
            bot_name = re.sub(r"[-_]+", " ", stem).strip().title()[:60] or "Robô novo"
        found = [label for key, label in (("antilink", "bloquear links"),
                 ("welcome", "boas-vindas"), ("antispam", "anti-spam"),
                 ("interactions", "interações")) if toggles[key]]
        known = ["menu", "regras", "ping", "antilink", "boasvindas", "abrir",
                 "fechar", "ban", "marcar", "promover", "rebaixar", "link",
                 "fechargrupo", "abrirgrupo", "todos", "hidetag", "sticker", "menuanime",
                 "tagall", "abrirgp", "fechagp",
                 "figurinha", "bemvindo", "welcome", "antispam",
                 "menubrincadeiras", "menupremium", "menufig", "menulogos", "modobrincadeira", "linkgp2", "ativargp",
                 "menulider", "menuplay", "infomestre", "figurinhas", "scheyot"]
        commands = [cmd for cmd in known
                    if re.search(r"(?<![a-z])" + cmd + r"(?![a-z])", text)]
        if not commands:
            commands = ["menu", "regras", "ping", "antilink on/off",
                        "boasvindas on/off", "abrir", "fechar", "ban"]
            if channel != "telegram":
                commands.append("marcar")
        description = ("Identificado do arquivo: " + ", ".join(found) + "."
                       if found else "Robô de grupos identificado do arquivo.")
        known_profile = infer_profile("custom", bot_name, source, description, commands)
        if known_profile in ("akame", "venom", "lady", "uzumaki", "sakura", "sakura_v6", "aleatory", "takeshi", "consultas", "consultas_telegram"):
            description = PROFILES[known_profile]["description"]
            commands = PROFILES[known_profile]["commands"]
            bot_name = PROFILES[known_profile]["name"]
        with db() as c:
            if c.execute("SELECT count(*) FROM service_accounts").fetchone()[0] >= 20:
                raise HTTPException(409, "Limite de 20 contas neste servidor")
            if channel == "telegram":
                existing = [r[0] for r in c.execute(
                    "SELECT token FROM service_accounts WHERE channel='telegram' AND token!=''")]
                primary = c.execute(
                    "SELECT value FROM settings WHERE key='telegram_token'").fetchone()
                if primary and primary[0]:
                    existing.append(primary[0])
                if any(decrypt(saved) == token for saved in existing):
                    raise HTTPException(409, "Este bot já está em uso. Crie um bot exclusivo para os grupos.")
            account_id = c.execute(
                "INSERT INTO service_accounts(name,channel,purpose,attendance,marketing,token) "
                "VALUES(?,?,'robots',0,0,?)",
                (bot_name, channel, encrypt(token) if token else "")).lastrowid
            c.execute(
                "INSERT INTO robot_configs(account_id,profile,antilink,welcome,antispam,"
                "interactions,prefix,description,source_name,commands,updated) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (account_id, known_profile, int(toggles["antilink"]), int(toggles["welcome"]),
                 int(toggles["antispam"]), int(toggles["interactions"]),
                PROFILES.get(known_profile, {}).get("prefix", "/" if channel == "telegram" else "!"),
                 description, source,
                 json.dumps(commands), time.time()))
            log_robot(c, account_id, f"Arquivo do robô enviado e identificado ({channel}). Aguardando conectar.", "ok")
            audit(c, str(session["admin_id"]), "robot_upload", account_id)
            return _public(c, _robot(c, account_id))

    @ui.post("/{account_id}/groups/lookup")
    def lookup(account_id: int, body: dict, session=Depends(admin)):
        peer = str(body.get("peer", "")).strip()
        if not re.fullmatch(r"-\d{5,20}", peer):
            raise HTTPException(422, "Informe o ID do grupo. Ex.: -1001234567890")
        with db() as c:
            row = _robot(c, account_id)
            if row["channel"] != "telegram":
                raise HTTPException(409, "No WhatsApp a lista de grupos aparece sozinha depois de conectar")
            c.execute(
                "INSERT INTO account_commands(account_id,action,created) VALUES(?,?,?)",
                (account_id, "group:" + peer, time.time()))
            audit(c, str(session["admin_id"]), "robot_group_lookup", account_id)
            return {"ok": True}

    @internal.post("/{account_id}/zapgram-forward")
    def zapgram_forward(account_id: int, body: dict):
        """ZapGram: enfileira a mensagem nos grupos de WhatsApp escolhidos,
        usando o número do robô de WhatsApp selecionado no painel."""
        with db() as c:
            _robot(c, account_id)
            current = config_of(c, account_id)
            cfg = clean_zapgram(c, (current.get("settings") or {}).get("zapgram") or {})
            text = str(body.get("text") or "")[:4000]
            if current["profile"] != "zapgram" or current["state"] != "running" or not text:
                return {"ok": True, "queued": 0}
            queued = 0
            if cfg["whatsapp_account_id"]:
                for peer in cfg["whatsapp_dests"]:
                    c.execute(
                        "INSERT INTO outbox(channel,peer,payload,status,available,created,connection_id,kind) "
                        "VALUES('whatsapp',?,?,'pending',0,?,?,'zapgram')",
                        (peer, json.dumps({"text": text, "options": []}, ensure_ascii=False),
                         time.time(), cfg["whatsapp_account_id"]))
                    queued += 1
            if queued:
                log_robot(c, account_id, f"ZapGram: mensagem encaminhada para {queued} grupo(s) do WhatsApp.", "ok")
            return {"ok": True, "queued": queued}

    @internal.post("/{account_id}/consultas")
    def consultas_proxy(account_id: int, body: dict):
        """Consulta efêmera no provedor licenciado do BOT-CONSULTAS.

        O token fica somente no ambiente do servidor. Nenhum resultado é
        gravado em SQLite, cache, log ou arquivo. Cartão, BIN, chkgg e banco
        são rejeitados por allowlist, não por convenção de nome.
        """
        allowed = {
            "cpf1", "cpf2", "cpf3", "cpf4", "tel1", "tel2", "tel3",
            "score", "nome", "nome2", "ip", "cep", "parentes", "beneficios",
            "placa1", "placa2", "vizinhos", "email", "site", "rg",
        }
        query_type = str(body.get("type") or "").strip().lower()
        query = str(body.get("query") or "").strip()[:160]
        if query_type not in allowed:
            raise HTTPException(422, "Tipo de consulta não permitido.")
        if not query:
            raise HTTPException(422, "Informe o valor da consulta.")
        with db() as c:
            row = _robot(c, account_id)
            cfg = config_of(c, account_id)
            if row["channel"] not in ("whatsapp", "telegram") or cfg["profile"] not in ("consultas", "consultas_telegram"):
                raise HTTPException(409, "Esta conta não é um BOT-CONSULTAS.")
            if cfg.get("state") not in (None, "", "running"):
                raise HTTPException(409, "BOT-CONSULTAS está pausado.")
        token = os.getenv("CONSULTAS_TOKEN", "").strip()
        endpoint = os.getenv("CONSULTAS_API_URL", "https://xanax-apis.online/api/consultas").strip()
        if not token:
            raise HTTPException(503, "Integração externa ainda não configurada no servidor.")
        try:
            response = httpx.get(endpoint, params={"type": query_type, "query": query, "apitoken": token}, timeout=15.0)
            response.raise_for_status()
            result = response.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, "O provedor externo não respondeu corretamente.")
        # A resposta só existe durante esta requisição; não é persistida.
        return {"ok": True, "type": query_type, "result": result}

    @internal.post("/{account_id}/robot-ai")
    def worker_robot_ai(account_id: int, body: dict):
        """IA compartilhada dos robôs: reusa a Assistente IA do painel.

        O worker manda só tarefa/pergunta (ou mídia marcada limitada);
        a chave fica no backend e nunca vai para o grupo nem terminal.
        """
        with db() as c:
            _robot(c, account_id)
            current = config_of(c, account_id)
        from .robot_ai import answer as robot_ai_answer
        result = robot_ai_answer(current, body if isinstance(body, dict) else {})
        with db() as c:
            log_robot(c, account_id,
                      "IA do robô: " + ("respondeu." if result.get("ok")
                                         else "não respondeu (" + str(result.get("code") or "erro") + ")."),
                      "ok" if result.get("ok") else "warn")
        return result

    @internal.post("/{account_id}/robot-config")
    def worker_config(account_id: int, body: dict):
        """Comandos no grupo (!antilink on/off) salvam aqui e o painel reflete."""
        with db() as c:
            _robot(c, account_id)
            current = config_of(c, account_id)
            for key in TOGGLES:
                if key in body:
                    current[key] = bool(body[key])
            if isinstance(body.get("prefix"), str) and re.fullmatch(r"[^\s\w]{1,3}", body["prefix"].strip()):
                current["prefix"] = body["prefix"].strip()
            if isinstance(body.get("settings"), dict):
                merged = dict(current.get("settings") or {})
                for key, value in list(body["settings"].items())[:80]:
                    if key != "zapgram" and re.fullmatch(r"[a-z0-9_]{1,40}", str(key)):
                        merged[key] = value if isinstance(value, (bool, int, str)) else bool(value)
                current["settings"] = merged
            c.execute(
                "INSERT INTO robot_configs(account_id,profile,antilink,welcome,antispam,interactions,settings,prefix,updated) VALUES(?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(account_id) DO UPDATE SET antilink=excluded.antilink,welcome=excluded.welcome,"
                "antispam=excluded.antispam,interactions=excluded.interactions,settings=excluded.settings,prefix=excluded.prefix,updated=excluded.updated",
                (account_id, current["profile"], int(current["antilink"]), int(current["welcome"]),
                 int(current["antispam"]), int(current["interactions"]),
                 json.dumps(current.get("settings") or {}), current["prefix"], time.time()))
            return {"ok": True, "config": current}

    app.include_router(ui)
    app.include_router(internal)
