"""v2.5.4 · Horário de atendimento humano configurável (setting support_hours_json).

Formato salvo (fuso America/Sao_Paulo):
{"seg":{"open":true,"start":"09:00","end":"18:00"}, ..., "dom":{"open":false,"start":"","end":""}}

Tudo que fala de horário (menus, IA, encaminhamento e recado fora do horário)
deriva daqui, então basta editar em Configurações → Suporte e IA.
"""
import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo('America/Sao_Paulo')
DAYS = ['seg', 'ter', 'qua', 'qui', 'sex', 'sab', 'dom']  # índice = datetime.weekday()
DAY_NAMES = {'seg': 'segunda-feira', 'ter': 'terça-feira', 'qua': 'quarta-feira', 'qui': 'quinta-feira',
             'sex': 'sexta-feira', 'sab': 'sábado', 'dom': 'domingo'}
DAY_SHORT = {'seg': 'Seg', 'ter': 'Ter', 'qua': 'Qua', 'qui': 'Qui', 'sex': 'Sex', 'sab': 'Sábado', 'dom': 'Domingo'}
DEFAULT = {d: {'open': True, 'start': '09:00', 'end': '18:00'} for d in DAYS[:5]}
DEFAULT['sab'] = {'open': True, 'start': '09:00', 'end': '15:00'}
DEFAULT['dom'] = {'open': False, 'start': '', 'end': ''}
DEFAULT_JSON = json.dumps(DEFAULT, ensure_ascii=False)
_TIME = re.compile(r'([01]\d|2[0-3]):([0-5]\d)')


def now_sp():
    """Relógio de Brasília. Testes substituem esta função."""
    return datetime.now(TZ)


def _minutes(value):
    m = _TIME.fullmatch(str(value or '').strip())
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def validate(value):
    """Valida o JSON do painel e devolve a versão canônica. Lança ValueError com mensagem amigável."""
    try:
        data = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        raise ValueError('Horário de atendimento inválido')
    if not isinstance(data, dict):
        raise ValueError('Horário de atendimento inválido')
    clean = {}
    for day in DAYS:
        item = data.get(day) or {}
        if not isinstance(item, dict):
            raise ValueError('Horário de atendimento inválido')
        is_open = item.get('open') in (True, 'true', 'on', 1, '1')
        if not is_open:
            clean[day] = {'open': False, 'start': '', 'end': ''}
            continue
        start, end = _minutes(item.get('start')), _minutes(item.get('end'))
        if start is None or end is None:
            raise ValueError(f'{DAY_SHORT[day]}: informe abertura e fechamento no formato 09:00')
        if end <= start:
            raise ValueError(f'{DAY_SHORT[day]}: o fechamento precisa ser depois da abertura')
        clean[day] = {'open': True, 'start': str(item['start']).strip(), 'end': str(item['end']).strip()}
    return json.dumps(clean, ensure_ascii=False)


def schedule(c=None):
    raw = ''
    if c is not None:
        row = c.execute("SELECT value FROM settings WHERE key='support_hours_json'").fetchone()
        raw = row['value'] if row else ''
    if raw:
        try:
            return json.loads(validate(raw))
        except ValueError:
            pass
    return json.loads(DEFAULT_JSON)


def _local(now):
    now = now or now_sp()
    return now.astimezone(TZ) if now.tzinfo else now.replace(tzinfo=TZ)


def is_open(c=None, now=None):
    now = _local(now)
    day = schedule(c)[DAYS[now.weekday()]]
    if not day['open']:
        return False
    minute = now.hour * 60 + now.minute
    return _minutes(day['start']) <= minute < _minutes(day['end'])


def closes_at(c=None, now=None):
    now = _local(now)
    day = schedule(c)[DAYS[now.weekday()]]
    return day['end'] if day['open'] else ''


def next_opening(c=None, now=None):
    """Próxima abertura da equipe (datetime) a partir de agora; None se a semana inteira estiver fechada."""
    now = _local(now)
    sched = schedule(c)
    for offset in range(0, 8):
        date = (now + timedelta(days=offset)).date()
        day = sched[DAYS[date.weekday()]]
        if not day['open']:
            continue
        start = _minutes(day['start'])
        opening = datetime(date.year, date.month, date.day, start // 60, start % 60, tzinfo=TZ)
        if opening > now:
            return opening
    return None


def hour_label(value):
    """'09:00' → '09h'; '09:30' → '09h30'."""
    h, m = str(value).split(':')
    return f'{h}h' if m == '00' else f'{h}h{m}'


def when_label(opening, now=None):
    """'hoje às 09h', 'amanhã às 09h' ou 'segunda-feira às 09h'."""
    if not opening:
        return 'assim que possível'
    now = _local(now)
    hour = hour_label(opening.strftime('%H:%M'))
    delta = (opening.date() - now.date()).days
    if delta == 0:
        return f'hoje às {hour}'
    if delta == 1:
        return f'amanhã ({DAY_NAMES[DAYS[opening.weekday()]]}) às {hour}'
    return f'{DAY_NAMES[DAYS[opening.weekday()]]} às {hour}'


def return_label(c=None, now=None):
    return when_label(next_opening(c, now), now)


def summary(c=None):
    """Resumo legível agrupando dias iguais: 'Seg a Sex: 09h às 18h · Sábado: 09h às 15h · Domingo: fechado'."""
    sched = schedule(c)
    parts, i = [], 0
    while i < len(DAYS):
        j = i
        while j + 1 < len(DAYS) and sched[DAYS[j + 1]] == sched[DAYS[i]] and DAYS[j + 1] not in ('sab', 'dom') and DAYS[i] not in ('sab', 'dom'):
            j += 1
        day = sched[DAYS[i]]
        name = DAY_SHORT[DAYS[i]] if i == j else f'{DAY_SHORT[DAYS[i]]} a {DAY_SHORT[DAYS[j]]}'
        parts.append(f'{name}: ' + (f'{hour_label(day["start"])} às {hour_label(day["end"])}' if day['open'] else 'fechado'))
        i = j + 1
    return ' · '.join(parts)


def status_message(c=None, now=None):
    """Frase curta usada nos menus de suporte e após encaminhar."""
    if is_open(c, now):
        return f'🟢 Nossa equipe humana atende agora (hoje até as {hour_label(closes_at(c, now))}).'
    return f'🌙 Nossa equipe humana está offline no momento. Retornamos {return_label(c, now)}.\n🕘 Horário de atendimento: {summary(c)} (Brasília).'


def ai_context(c=None, now=None):
    """Trecho da base de conhecimento da IA."""
    state = (f'AGORA: equipe ONLINE (atende até {hour_label(closes_at(c, now))}).' if is_open(c, now)
             else f'AGORA: equipe OFFLINE. Um especialista responde {return_label(c, now)}.')
    return f'HORÁRIO DA EQUIPE HUMANA (Brasília): {summary(c)}. {state}'
