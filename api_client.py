"""
Единый HTTP-клиент для org.infobasket.su.

- requests.Session() с keep-alive (одно TLS-рукопожатие вместо десятков)
- TTL-кэш GetOnline / GetOnlinePlays. Срок жизни зависит от ПОЛНОТЫ протокола:
    * матч не завершён (LIVE / запланирован)        — 20 сек
    * завершён, протокол полный                      — сутки
    * завершён, протокол неполный                    — 60 сек
  Федерация выгружает протокол после окончания игры, поэтому неполный протокол
  нельзя «замораживать» на сутки.
- Протокола ещё нет (API отдаёт строку "BadRequest") — не кэшируется,
  отдаём состояние 'not_uploaded', чтобы UI показал понятное сообщение.
- Потокобезопасность (threading.Lock).
"""
import time
import threading
import requests

BASE_URL = "https://org.infobasket.su"

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://belarus.russiabasket.ru/'
}

# TTL кэша (секунды)
TTL_LIVE = 20
TTL_LOG = 20
TTL_INCOMPLETE = 60
TTL_FINISHED = 24 * 3600

# PosID участников протокола (StartType == 3, тренеры)
# 1000 — главный тренер МАТЧА. Именно его подписывает официальный протокол
# (проверено по сайту belarus.russiabasket.ru: 1093737, 1093894, 1093895).
# 1001 — ассистент; на официальном протоколе не выводится.
POS_HEAD_COACH = 1000
POS_ASSISTANT_COACH = 1001

# Меньше стольких игроков у команды — протокол считаем неполным
MIN_PLAYERS_PER_TEAM = 5

_session = requests.Session()
_session.headers.update(HEADERS)

_cache = {}          # key -> (expires_at, payload)
_cache_lock = threading.Lock()


def _cache_get(key):
    with _cache_lock:
        entry = _cache.get(key)
        if entry and entry[0] > time.monotonic():
            return entry[1]
        if entry:
            _cache.pop(key, None)
    return None


def _cache_set(key, payload, ttl):
    with _cache_lock:
        # Уборка протухших записей, чтобы кэш не рос бесконечно
        if len(_cache) > 400:
            now = time.monotonic()
            for k in [k for k, (exp, _) in _cache.items() if exp <= now]:
                _cache.pop(k, None)
        _cache[key] = (time.monotonic() + ttl, payload)


def get_json(path, params=None, timeout=20):
    """
    GET с возвратом JSON. API иногда отдаёт строку "BadRequest" с кодом 200 —
    в этом случае возвращаем None.
    """
    try:
        r = _session.get(f"{BASE_URL}/{path}", params=params, timeout=timeout)
        r.raise_for_status()
        data = r.json()
        return data if not isinstance(data, str) else None
    except Exception:
        return None


# ==========================================
# ПОЛНОТА ПРОТОКОЛА И TTL
# ==========================================
def protocol_status(data):
    """
    Что уже выгружено федерацией в протокол матча.

    Returns:
        dict: players {1: n, 2: n}, heads {1: bool, 2: bool}, complete (bool)
    """
    players = {1: 0, 2: 0}
    heads = {1: False, 2: False}
    for s in data.get('OnlineStarts') or []:
        tn = s.get('TeamNumber')
        if tn not in players:
            continue
        st = s.get('StartType')
        if st == 1:
            players[tn] += 1
        elif st == 3 and s.get('PosID') == POS_HEAD_COACH:
            heads[tn] = True
    complete = all(players[t] >= MIN_PLAYERS_PER_TEAM for t in (1, 2)) and heads[1] and heads[2]
    return {'players': players, 'heads': heads, 'complete': complete}


def online_ttl(data):
    """Срок кэша для ответа GetOnline по его состоянию."""
    status = data.get('GameStatus', 0)
    if status != 1:
        return TTL_LIVE  # LIVE или ещё не начат
    if protocol_status(data)['complete']:
        return TTL_FINISHED
    return TTL_INCOMPLETE  # завершён, но протокол ещё дозагружается


# ==========================================
# GetOnline
# ==========================================
def fetch_online_state(game_id, force_refresh=False):
    """
    GetOnline/{game_id} с TTL-кэшем.

    Returns:
        (state, data):
            'ok'           — данные получены (data — dict);
            'not_uploaded' — федерация ещё не выгрузила протокол (API вернул "BadRequest");
            'error'        — сеть / HTTP / не-JSON (data = None).
    """
    key = f"online:{game_id}"
    if not force_refresh:
        cached = _cache_get(key)
        if cached is not None:
            return 'ok', cached

    try:
        r = _session.get(f"{BASE_URL}/Widget/GetOnline/{game_id}",
                         params={'format': 'json', 'lang': 'ru'}, timeout=20)
        r.raise_for_status()
        data = r.json()
    except Exception:
        return 'error', None

    if not isinstance(data, dict):
        return 'not_uploaded', None

    _cache_set(key, data, online_ttl(data))
    return 'ok', data


def get_online(game_id, force_refresh=False):
    """GetOnline/{game_id} (dict) или None, если данных нет."""
    state, data = fetch_online_state(game_id, force_refresh)
    return data if state == 'ok' else None


# ==========================================
# ЛОГ СОБЫТИЙ (Api/GetOnlinePlays)
# ==========================================
def get_play_log_raw(game_id, force_refresh=False):
    """Сырой текстовый лог Api/GetOnlinePlays/{game_id} с TTL-кэшем (возможно пустой)."""
    key = f"log:{game_id}"
    if not force_refresh:
        cached = _cache_get(key)
        if cached is not None:
            return cached

    raw = ""
    try:
        r = _session.get(f"{BASE_URL}/Api/GetOnlinePlays/{game_id}", params={'last': 0}, timeout=20)
        if r.status_code == 200:
            raw = r.text.strip('"')
    except Exception:
        raw = ""

    _cache_set(key, raw, TTL_LOG)
    return raw


def parse_log_row(row):
    """
    Парсит одну CSV-строку лога в dict события.
    Формат: PlayID, ?, PlayPeriod, PlaySecond, ?, StartID, ParentPlayID, PlayTypeID, ..., SysStatus(11)
    """
    def _int(x):
        try:
            return int(x)
        except (ValueError, TypeError):
            return 0

    if len(row) < 12:
        return None
    return {
        'PlayID': _int(row[0]),
        'PlayPeriod': _int(row[2]),
        'PlaySecond': _int(row[3]),
        'StartID': _int(row[5]),
        'ParentPlayID': _int(row[6]) or None,
        'PlayTypeID': _int(row[7]),
        'SysStatus': _int(row[11]),
    }


def get_play_log_rows(game_id, force_refresh=False):
    """Лог событий в виде списка dict (только валидные строки)."""
    raw = get_play_log_raw(game_id, force_refresh=force_refresh)
    rows = []
    for chunk in raw.split(';'):
        if not chunk:
            continue
        parts = chunk.split(',')
        if len(parts) > 8:
            ev = parse_log_row(parts)
            if ev is not None:
                rows.append(ev)
    return rows


def invalidate_game(game_id):
    """Сброс кэша конкретного матча (для принудительного обновления)."""
    with _cache_lock:
        _cache.pop(f"online:{game_id}", None)
        _cache.pop(f"log:{game_id}", None)


# ==========================================
# УЧАСТНИКИ ПРОТОКОЛА: ТРЕНЕРЫ И РОЛИ
# ==========================================
def match_head_coach(data, team_number):
    """
    Главный тренер ЭТОГО матча для команды (TeamNumber 1 или 2) — запись OnlineStarts
    со StartType 3 и PosID 1000. None, если в протоколе тренер не назначен.

    Не используем GameTeams[].Coach: это сезонный тренер команды, он часто
    не совпадает с тем, кто подписан на протоколе конкретного матча.
    """
    for s in data.get('OnlineStarts') or []:
        if (s.get('StartType') == 3
                and s.get('TeamNumber') == team_number
                and s.get('PosID') == POS_HEAD_COACH):
            return s
    return None


def start_role(start):
    """
    Роль участника по записи OnlineStarts.
    StartType 1 — игрок; StartType 3 — тренер: 1000 → «Тренер» (главный),
    1001 → «Ассистент тренера».
    """
    st = start.get('StartType')
    if st == 1:
        return 'Игрок'
    if st == 3:
        return 'Тренер' if start.get('PosID') == POS_HEAD_COACH else 'Ассистент тренера'
    return 'Персонал'
