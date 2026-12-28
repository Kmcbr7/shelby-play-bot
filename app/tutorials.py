"""Biblioteca de vídeos tutoriais por links aprovados pelo proprietário.

Só links https cadastrados no painel e ativos podem ser citados pela IA ou
pelo fluxo. Nada é baixado e a IA nunca busca vídeo no YouTube sozinha.
"""
import re
import time
import unicodedata
from urllib.parse import urlparse

SCHEMA = """
CREATE TABLE IF NOT EXISTS tutorials(
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  kind TEXT DEFAULT 'video',
  url TEXT DEFAULT '',
  content TEXT DEFAULT '',
  device TEXT DEFAULT '',
  app TEXT DEFAULT '',
  category TEXT DEFAULT 'tv',
  topic TEXT DEFAULT 'instalar',
  keywords TEXT DEFAULT '',
  active INTEGER DEFAULT 1,
  sort_order INTEGER DEFAULT 0,
  created REAL,
  updated REAL
);
CREATE INDEX IF NOT EXISTS idx_tutorials_active ON tutorials(active, sort_order, id);
"""

CATEGORIES = {
    'tv': 'TV e planos',
    'app_tv': 'App TV',
    'apps_modificados': 'Apps modificados',
    'fluxos': 'Fluxos prontos',
    'cursos_ebooks': 'Cursos e eBooks',
    'prompts': 'Prompts para IA',
    'scripts': 'Scripts',
    'programacao': 'Programação',
    'desenvolvimento': 'Desenvolvimento',
    'web_design': 'Web Design',
    'bots_automacoes': 'Bots e automações',
    'manutencao': 'Assistência Técnica',
    'outro_servico': 'Outro serviço',
    'geral': 'Geral / todos',
}

KINDS = {
    'video': 'Vídeo por link',
    'texto': 'Texto passo a passo',
    'ambos': 'Vídeo + texto',
}

TOPICS = {
    'instalar': 'Instalar / começar',
    'entrar': 'Entrar com acesso',
    'usar': 'Como usar',
    'travamento': 'Problema / travamento',
    'renovar': 'Renovar / validade',
    'teste': 'Teste gratuito',
    'entrega': 'Entrega / baixar arquivo',
    'outro': 'Outro assunto',
}

_TOPIC_WORDS = {
    'instalar': 'instalar instalação baixar download loja configurar setup',
    'entrar': 'entrar login acesso usuario senha conectar primeiro acesso como acessar',
    'travamento': 'travando travamento lento congelando buffer reprodução conteúdo canal não abre',
    'renovar': 'renovar renovação vencimento vencer pagar novamente',
    'teste': 'teste testar gratuito grátis experimentar',
    'usar': 'como usar utilizar funciona tutorial passo a passo',
    'entrega': 'entrega baixar download arquivo recebido onde está',
}


def _clean(value, limit):
    return re.sub(r'\s+', ' ', str(value or '')).strip()[:limit]


def validate_url(url):
    url = _clean(url, 500)
    parsed = urlparse(url)
    if parsed.scheme != 'https' or not parsed.netloc or '.' not in parsed.netloc:
        raise ValueError('Cole um link válido começando com https:// (ex.: link do YouTube).')
    if parsed.username or parsed.password:
        raise ValueError('O link não pode conter usuário ou senha. Cole só o endereço do vídeo.')
    return url


def normalize(body):
    title = _clean(body.get('title'), 120)
    if len(title) < 3:
        raise ValueError('Dê um nome claro ao tutorial, ex.: Instalar na Smart TV Samsung.')
    topic = _clean(body.get('topic') or 'instalar', 30).lower()
    if topic not in TOPICS:
        topic = 'outro'
    category = _clean(body.get('category') or 'geral', 40).lower()
    if category not in CATEGORIES:
        category = 'geral'
    try:
        sort_order = int(body.get('sort_order') or 0)
    except (TypeError, ValueError):
        sort_order = 0
    kind = _clean(body.get('kind') or 'video', 20).lower()
    if kind not in KINDS:
        kind = 'video'
    content = str(body.get('content') or '').strip()[:4000]
    url = _clean(body.get('url'), 500)
    if kind in ('video', 'ambos'):
        url = validate_url(url)
    elif url:
        url = validate_url(url)
    if kind in ('texto', 'ambos') and len(content) < 10:
        raise ValueError('Escreva o passo a passo aprovado do tutorial em texto.')
    return {
        'title': title,
        'kind': kind,
        'url': url,
        'content': content,
        'device': _clean(body.get('device'), 80),
        'app': _clean(body.get('app'), 80),
        'category': category,
        'topic': topic,
        'keywords': _clean(body.get('keywords'), 300),
        'active': 1 if body.get('active', True) not in (False, 0, '0', 'false', '') else 0,
        'sort_order': max(-999, min(999, sort_order)),
    }


def list_tutorials(c, active_only=False):
    where = 'WHERE active=1' if active_only else ''
    rows = c.execute(
        f'SELECT * FROM tutorials {where} ORDER BY sort_order, id'
    ).fetchall()
    return [dict(r) for r in rows]


def create_tutorial(c, body):
    data = normalize(body)
    now = time.time()
    tid = c.execute(
        'INSERT INTO tutorials(title,kind,url,content,device,app,category,topic,keywords,active,sort_order,created,updated)'
        ' VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (data['title'], data['kind'], data['url'], data['content'], data['device'], data['app'], data['category'], data['topic'],
         data['keywords'], data['active'], data['sort_order'], now, now),
    ).lastrowid
    return dict(c.execute('SELECT * FROM tutorials WHERE id=?', (tid,)).fetchone())


def update_tutorial(c, tid, body):
    current = c.execute('SELECT * FROM tutorials WHERE id=?', (tid,)).fetchone()
    if not current:
        return None
    merged = dict(current)
    merged.update(body or {})
    data = normalize(merged)
    c.execute(
        'UPDATE tutorials SET title=?,kind=?,url=?,content=?,device=?,app=?,category=?,topic=?,keywords=?,active=?,sort_order=?,updated=? WHERE id=?',
        (data['title'], data['kind'], data['url'], data['content'], data['device'], data['app'], data['category'], data['topic'],
         data['keywords'], data['active'], data['sort_order'], time.time(), tid),
    )
    return dict(c.execute('SELECT * FROM tutorials WHERE id=?', (tid,)).fetchone())


def _norm(text):
    text = unicodedata.normalize('NFKD', str(text or '').casefold())
    return ''.join(ch for ch in text if not unicodedata.combining(ch))


def _tokens(text):
    return {w for w in re.findall(r'[a-z0-9]{3,}', _norm(text))}


def pick_tutorial(c, text='', device='', app='', topic='', category=''):
    """Escolhe o tutorial ativo mais parecido; sem casamento, retorna None."""
    rows = list_tutorials(c, active_only=True)
    if not rows:
        return None
    haystack = _norm(' '.join([text or '', device or '', app or '']))
    words = _tokens(haystack)
    best, best_score = None, 0
    for row in rows:
        score = 0
        if topic and row['topic'] == topic:
            score += 6
        if category and row.get('category') == category:
            score += 6
        elif category and row.get('category') == 'geral':
            score += 1
        cat_words = _tokens(CATEGORIES.get(row.get('category',''), ''))
        if words & cat_words:
            score += 3
        topic_words = _tokens(_TOPIC_WORDS.get(row['topic'], ''))
        if words & topic_words:
            score += 4
        for field, weight in (('device', 5), ('app', 5), ('keywords', 3), ('title', 2)):
            value = _norm(row[field])
            if value and value in haystack:
                score += weight + 2
            elif words & _tokens(row[field]):
                score += weight
        # Tutorial genérico (sem aparelho/app) serve como reserva fraca.
        if not row['device'] and not row['app'] and (topic and row['topic'] == topic or words & topic_words):
            score += 1
        if score > best_score:
            best, best_score = row, score
    return best if best_score >= 4 else None


def tutorial_line(row):
    if not row:
        return ''
    parts = []
    if row.get('kind') in ('texto', 'ambos') and row.get('content'):
        parts.append(f"📋 Passo a passo aprovado · {row['title']}:\n{row['content'][:2500]}")
    if row.get('kind') in ('video', 'ambos') and row.get('url'):
        parts.append(f"🎬 Vídeo tutorial: {row['title']}\n{row['url']}")
    return '\n\n'.join(parts)


def append_tutorial(c, answer, text='', device='', app='', topic='', category=''):
    """Acrescenta o link aprovado à resposta, uma única vez."""
    if not answer:
        return answer
    row = pick_tutorial(c, text=text, device=device, app=app, topic=topic, category=category)
    if not row or (row.get('url') and row['url'] in answer) or (row.get('content') and row['content'][:80] in answer):
        return answer
    return answer.rstrip() + '\n\n' + tutorial_line(row)


def knowledge_lines(c):
    rows = list_tutorials(c, active_only=True)
    if not rows:
        return ('TUTORIAIS: nenhum tutorial cadastrado. Instrua por texto, passo a passo, '
                'e nunca invente nem cite link de vídeo.')
    lines = []
    for r in rows[:30]:
        extra = ' · '.join(x for x in [CATEGORIES.get(r.get('category',''), ''), r['device'], r['app'], TOPICS.get(r['topic'], r['topic'])] if x)
        line = f"- {r['title']} [{KINDS.get(r.get('kind','video'), 'Vídeo')}]" + (f' ({extra})' if extra else '')
        if r.get('url'):
            line += f": {r['url']}"
        if r.get('content'):
            line += f"\n  Passo a passo aprovado (siga sem inventar): {r['content'][:1200]}"
        lines.append(line)
    return ('TUTORIAIS APROVADOS em vídeo, texto ou ambos (só estes links/passos podem ser citados; escolha pelo aparelho, '
            'aplicativo e assunto; se nenhum combinar, instrua por texto sem inventar link):\n'
            + '\n'.join(lines))
