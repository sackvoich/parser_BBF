"""
Единый HTTP-клиент для org.infobasket.su.

- requests.Session() с keep-alive (одно TLS-рукопожатие вместо десятков)
- TTL-кэш GetOnline / GetOnlinePlays: LIVE — 20 сек, завершённые — сутки
- потокобезопасность (threading.Lock)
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
TTL_FINISHED = 24 * 3600
TTL_DEFAULT = 60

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
        # Простая уборка протухших записей, чтобы кэш не рос бесконечно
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


def get_online(game_id, force_refresh=False):
    """
    GetOnline/{game_id} с TTL-кэшем.
    Завершённый матч (GameStatus == 1) кэшируется на сутки, LIVE — на 20 сек.
    """
    key = f"online:{game_id}"
    if not force_refresh:
        cached = _cache_get(key)
        if cached is not None:
            return cached

    data = get_json(f"Widget/GetOnline/{game_id}", {'format': 'json', 'lang': 'ru'})
    if isinstance(data, dict):
        status = data.get('GameStatus', 0)
        ttl = TTL_FINISHED if status == 1 else TTL_LIVE
        _cache_set(key, data, ttl)
    return data if isinstance(data, dict) else None


def get_play_log_raw(game_id, force_refresh=False):
    """
    Сырой текстовый лог Api/GetOnlinePlays/{game_id} с TTL-кэшем.
    Возвращает строку (возможно пустую).
    """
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

    _cache_set(key, raw, TTL_LIVE)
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
# УЧАСТНИКИ МАТЧА: роли и тренеры
# ==========================================
# PosID в OnlineStarts для тренеров (StartType == 3)
POS_HEAD_COACH = 1000
POS_ASSISTANT_COACH = 1001


def start_role(start):
    """
    Роль участника протокола по записи OnlineStarts.
    StartType 1 — игрок; StartType 3 — тренер (главный или ассистент по PosID).
    """
    st = start.get('StartType')
    if st == 1:
        return 'Игрок'
    if st == 3:
        pos = start.get('PosID')
        if pos == POS_HEAD_COACH:
            return 'Главный тренер'
        if pos == POS_ASSISTANT_COACH:
            return 'Ассистент тренера'
        return 'Тренер'
    return 'Тренер'


def _display_no(start):
    try:
        return int(start.get('DisplayNumber') or 0)
    except (ValueError, TypeError):
        return 0


def coaches_by_team(roster_data):
    """
    Тренеры каждой команды из OnlineStarts: {TeamNumber: [start, ...]}.
    Главный тренер (PosID 1000) — первым, остальные по порядковому номеру.

    ВАЖНО: GameTeams[].Coach из API НЕ используется как источник главного тренера —
    там часто возвращается ассистент (PosID 1001).
    """
    result = {}
    for s in roster_data.get('OnlineStarts', []) or []:
        if s.get('StartType') != 3 or not s.get('StartID'):
            continue
        result.setdefault(s.get('TeamNumber'), []).append(s)

    for tn, lst in result.items():
        lst.sort(key=lambda s: (
            0 if s.get('PosID') == POS_HEAD_COACH else 1,
            _display_no(s),
            s.get('StartID') or 0,
        ))
    return result
