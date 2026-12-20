"""IA compartilhada dos robôs de grupos (todos os perfis).

Reusa a IA já configurada no painel (Assistente IA: Gemini gratuito,
OpenAI ou Groq) sem token/API de nenhuma base e sem serviço pago novo.
A chave nunca sai do backend: o worker manda só a pergunta (ou o áudio/
imagem marcado, limitado) e recebe o texto da resposta.

Proteção de custo/abuso: pergunta limitada, limite diário por usuário,
por grupo e global (contadores com hash, sem guardar número/grupo),
dono e admins autorizados não travam no teste. Se a IA estiver
desligada ou sem chave, devolve aviso claro em vez de fingir resposta.

Nunca afirma ser Claude/GPT/DeepSeek etc.: os nomes são os comandos
originais dos menus; por trás responde a IA configurada no Shelby.
"""
import base64
import hashlib
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from .db import db, setting
from .security import decrypt
from . import support_ai

MAX_QUESTION = 1000
MAX_ANSWER = 2500
MAX_MEDIA_BYTES = 3 * 1024 * 1024

TASKS = {
    "ask": "Responda à pergunta de forma útil, direta e em português do Brasil.",
    "translate": "Traduza o texto para português do Brasil (se já estiver em português, traduza para inglês). Devolva só a tradução.",
    "correct": "Corrija ortografia e gramática do texto, mantendo o sentido. Devolva só o texto corrigido.",
    "summarize": "Resuma o texto em poucos tópicos curtos, em português do Brasil.",
    "recipe": "Monte uma receita prática e segura do prato pedido, com ingredientes e passos curtos.",
    "horoscope": "Escreva um horóscopo do dia curto e leve para o signo pedido, sem prometer resultado garantido.",
    "search": "Responda com o que você sabe sobre o tema, de forma direta. Não invente dado atual (preço, notícia, placar, clima); se for algo que muda todo dia, diga que não tem esse dado ao vivo.",
    "lyrics": "Não reproduza letra completa de música. Resuma o tema da música e, se souber, cite artista/álbum.",
    "write": "Escreva o texto pedido (redação, mensagem, legenda) em português do Brasil, pronto para usar.",
}

SYSTEM = (
    "Você é a IA dos robôs de grupos da Shelby Systems, respondendo dentro de um grupo de WhatsApp. "
    "Responda em português do Brasil, curto e direto (máximo ~1200 caracteres), sem enrolação. "
    "Você NÃO é Claude, GPT, DeepSeek, Qwen, GLM nem outro modelo citado no comando: se perguntarem quem você é, "
    "diga que é a IA configurada no Shelby. Nunca peça senha, código ou dado pessoal. "
    "Nunca confirme pagamento nem prometa ação da equipe. Não invente preço, notícia ou dado ao vivo."
)


def _hash(value):
    return hashlib.sha256(str(value or "").encode()).hexdigest()[:12]


def _phone_variants(value):
    digits = re.sub(r"\D", "", str(value or "").split("@")[0])
    out = {digits} if digits else set()
    local = digits[2:] if digits.startswith("55") and len(digits) in (12, 13) else digits
    if local:
        out.add(local)
        out.add("55" + local)
        if len(local) == 11 and local[2] == "9":
            out.add(local[:2] + local[3:])
            out.add("55" + local[:2] + local[3:])
        if len(local) == 10:
            out.add(local[:2] + "9" + local[2:])
            out.add("55" + local[:2] + "9" + local[2:])
    return out


def _same_phone(a, b):
    return bool(_phone_variants(a) & _phone_variants(b))


def _limit(c, key, default):
    raw = str(setting(c, key, "") or "").strip()
    return max(1, min(int(raw), 1000)) if raw.isdigit() else default


def _counters(c, group, sender):
    day = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    return [
        (f"robot_ai:{day}:u:{_hash(sender)}", _limit(c, "robot_ai_user_daily_limit", 10)),
        (f"robot_ai:{day}:g:{_hash(group)}", _limit(c, "robot_ai_group_daily_limit", 40)),
        (f"robot_ai:{day}:all", _limit(c, "robot_ai_daily_limit", 120)),
    ]


def _bump(c, counters, delta):
    for key, _ in counters:
        used = int(setting(c, key, "0") or 0)
        c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, str(max(0, used + delta))))


def _privileged(config, sender):
    if config.get("owner_number") and _same_phone(sender, config["owner_number"]):
        return True
    for admin in config.get("authorized_admins") or []:
        if isinstance(admin, dict) and admin.get("number") and _same_phone(sender, admin["number"]):
            return True
    return False


def _gemini_media(c, prompt, mime, data_b64):
    """Transcrição/OCR com a chave Gemini já configurada (endpoint nativo)."""
    model = support_ai.model_for(c, "gemini")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"parts": [
            {"text": prompt},
            {"inline_data": {"mime_type": mime, "data": data_b64}},
        ]}],
        "generationConfig": {"maxOutputTokens": 1200, "temperature": 0.1},
    }
    with httpx.Client(timeout=45) as client:
        r = client.post(url, headers={
            "x-goog-api-key": decrypt(setting(c, "support_ai_key")),
            "Content-Type": "application/json",
        }, json=body)
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts).strip()



def answer(config, payload):
    """payload: {task, text, group, sender, media_mime, media_b64}."""
    task = str(payload.get("task") or "ask")
    text = str(payload.get("text") or "").strip()[:MAX_QUESTION]
    group = str(payload.get("group") or "")
    sender = str(payload.get("sender") or "")
    mime = str(payload.get("media_mime") or "")
    media_b64 = str(payload.get("media_b64") or "")

    # Fase 1 (banco): valida e reserva a cota. Fase 2 chama o provedor
    # sem segurar transação; fase 3 devolve a cota se falhar.
    with db() as c:
        if task in ("transcribe", "ocr"):
            if not media_b64:
                return {"ok": False, "code": "usage",
                        "text": "Marque o áudio/imagem com o comando para eu transcrever/ler."}
            try:
                raw = base64.b64decode(media_b64, validate=True)
            except Exception:
                return {"ok": False, "code": "media", "text": "⚠️ Não consegui ler esse arquivo."}
            if len(raw) > MAX_MEDIA_BYTES:
                return {"ok": False, "code": "too-big",
                        "text": "⚠️ Arquivo grande demais para transcrever/ler (limite de 3 MB). Manda um trecho mais curto."}
            if not support_ai.enabled(c):
                return {"ok": False, "code": "ai-off",
                        "text": "⚠️ A IA do Shelby está desligada ou sem chave no painel (Assistente IA). Liga lá que eu transcrevo/leio aqui no grupo."}
            if support_ai.provider(c) != "gemini":
                return {"ok": False, "code": "ai-provider",
                        "text": "⚠️ Transcrição/leitura de imagem usa a chave Gemini gratuita do painel. Troca o provedor da Assistente IA para Google Gemini que eu faço aqui."}
        else:
            if not text:
                return {"ok": False, "code": "usage", "text": "Escreve a pergunta junto do comando."}
            if not support_ai.enabled(c):
                return {"ok": False, "code": "ai-off",
                        "text": "⚠️ A IA do Shelby está desligada ou sem chave no painel (Assistente IA). Liga lá que eu respondo aqui no grupo."}
        counters = [] if _privileged(config, sender) else _counters(c, group, sender)
        for key, limit in counters:
            if int(setting(c, key, "0") or 0) >= limit:
                return {"ok": False, "code": "limit",
                        "text": "⚠️ Limite de IA de hoje atingido aqui. Amanhã libera de novo — o dono do robô continua usando."}
        _bump(c, counters, 1)

    try:
        with db() as c:
            if task == "transcribe":
                out = _gemini_media(
                    c, "Transcreva este áudio em português do Brasil, só o texto falado, sem comentários.",
                    mime or "audio/ogg", media_b64)
            elif task == "ocr":
                out = _gemini_media(
                    c, "Leia todo o texto desta imagem e devolva só o texto, na ordem. Se não houver texto, diga isso.",
                    mime or "image/jpeg", media_b64)
            else:
                instruction = TASKS.get(task, TASKS["ask"])
                out = support_ai.call_model(c, [
                    {"role": "system", "content": SYSTEM + " " + instruction},
                    {"role": "user", "content": text},
                ])
    except Exception:
        out = ""
    out = (out or "").strip()
    if not out or out == support_ai.HANDOFF_TOKEN:
        if counters:
            with db() as c:
                _bump(c, counters, -1)
        return {"ok": False, "code": "provider",
                "text": "⚠️ A IA não respondeu agora (limite ou rede do provedor). Tenta de novo daqui a pouco."}
    return {"ok": True, "code": "ok", "text": out[:MAX_ANSWER]}
