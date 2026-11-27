"""
Обнаружение активных турниров в API ИнфоБаскет.

Логика:
    1. Иерархия API: Сезон -> Федерация -> Раздел (Мужчины/Женщины/...) -> Турнир -> Этапы.
    2. Точка входа — корень БФБ текущего сезона (ищется динамически через несколько команд).
    3. Турнир считается активным, если у него есть матчи в календаре ±window_days.
    4. Календарь по родительскому узлу агрегирует матчи всех дочерних этапов.
    5. Календари турниров опрашиваются ПАРАЛЛЕЛЬНО (ThreadPoolExecutor).
"""
from datetime import date, datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

from api_client import get_json as _get_json

# Часовой пояс БФБ (Минск, UTC+3) — фиксированный, чтобы «сегодня»
# не съезжало на серверах в UTC (Render) с полуночи до 3 ночи.
MINSK_TZ = timezone(timedelta(hours=3))

# Резервный корень БФБ сезона 2026/2027 (если динамический поиск не сработал)
BFB_ROOT_ID = 56296

# Команды-«якоря» для поиска актуального сезона (несколько клубов, не только Гродно)
ANCHOR_TEAM_IDS = (25722, 25724, 25802)  # Борисфен, Гродно-93, МИНСК


def today_minsk():
    """Текущая дата по Минску (независимо от TZ сервера)."""
    return datetime.now(MINSK_TZ).date()


def get_comps_children(comp_id):
    """Дочерние узлы турнира (этапы/группы). Пустой список — узел листовой."""
    data = _get_json(f"Widget/CompIssue/{comp_id}", {'format': 'json', 'lang': 'ru'})
    if not data:
        return []
    return data.get('Comps') or data.get('Children') or []


def get_calendar_games(comp_id, days_back=7, days_forward=7):
    """Матчи турнира (со всеми дочерними этапами) за период вокруг сегодня."""
    data = _get_json(
        "Comp/GetCalendarCarousel/",
        {'comps': comp_id, 'from': f'today-{days_back}', 'to': f'today+{days_forward}', 'format': 'json', 'lang': 'ru'}
    )
    if isinstance(data, list):
        return data
    return []


def find_bfb_root():
    """
    Актуальный корень БФБ: ищем свежий сезон через несколько команд-якорей,
    затем в дереве сезона находим узел «БФБ». Fallback — резервный ID.
    """
    for team_id in ANCHOR_TEAM_IDS:
        try:
            data = _get_json(f"Widget/GetTeamSeasons/{team_id}", {'format': 'json', 'lang': 'ru'})
            if isinstance(data, list) and data:
                season_id = data[0]['CompID']  # самый свежий сезон
                for child in get_comps_children(season_id):
                    if child.get('CompShortNameRu') == 'БФБ':
                        return child['CompID']
        except Exception:
            continue
    return BFB_ROOT_ID


def _parse_game_date(g):
    """dd.mm.yyyy -> date (date.max при мусоре)."""
    try:
        d, m, y = g.get('GameDate', '').split('.')
        return date(int(y), int(m), int(d))
    except Exception:
        return date.max


def _parse_game_time(g):
    """HH:MM -> минуты от полуночи (для сортировки внутри одного дня)."""
    raw = g.get('GameTimeMsk') or g.get('GameTime') or ''
    try:
        h, m = str(raw).split(':')[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return 24 * 60  # без времени — в конец дня


def game_sort_key(g, today=None):
    """
    LIVE > сегодня/будущие (по возрастанию даты и времени) > прошедшие (недавние сверху).
    Внутри одного дня матчи сортируются по времени начала.
    """
    if today is None:
        today = today_minsk()
    status = g.get('GameStatus', 0)
    gd = _parse_game_date(g)
    tm = _parse_game_time(g)
    if status == 2:
        return (0, 0, tm)
    if gd >= today:
        return (1, gd.toordinal(), tm)
    return (2, -gd.toordinal(), -tm)


def sort_games(games):
    """Хронологическая сортировка матчей (LIVE сверху, затем ближайшие)."""
    today = today_minsk()
    return sorted(games, key=lambda g: game_sort_key(g, today))


def refresh_comp_games(comp_entry, days_back=7, days_forward=7):
    """
    Точечное обновление списка матчей одного турнира (без полного ре-скана).
    Обновляет comp_entry по ссылке. Возвращает количество матчей.
    """
    games = get_calendar_games(comp_entry['comp_id'], days_back, days_forward)
    games_sorted = sort_games(games)
    comp_entry['games'] = games_sorted
    comp_entry['games_count'] = len(games_sorted)
    if games_sorted:
        comp_entry['nearest_game'] = games_sorted[0]
        comp_entry['nearest_date'] = games_sorted[0].get('GameDate', '')
    return len(games_sorted)


def has_live_games(comp_entry):
    """Есть ли в турнире хотя бы один LIVE-матч прямо сейчас."""
    return any(g.get('GameStatus') == 2 for g in comp_entry.get('games', []))


def discover_active_comps(days_back=7, days_forward=7, verbose=False):
    """
    Находит активные турниры БФБ: обходит дерево от корня и проверяет календарь.

    Календари всех турниров опрашиваются параллельно (до 8 потоков).

    Returns:
        list[dict]: {comp_id, name, section, games_count, games,
                     nearest_date, nearest_game} — по убыванию числа игр
    """
    def log(msg):
        if verbose:
            print(msg)

    root = find_bfb_root()
    log(f"[i] Корень БФБ: {root}")

    sections = get_comps_children(root)

    # Собираем список турниров (разделы опрашиваем параллельно)
    section_list = [
        (s.get('CompID'), s.get('CompShortNameRu') or '')
        for s in sections if s.get('CompID') and (s.get('CompShortNameRu') or '')
    ]

    tournaments = []  # (t_id, t_name, sec_name)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for (sec_id, sec_name), children in zip(
            section_list,
            pool.map(lambda sc: get_comps_children(sc[0]), section_list)
        ):
            for t in children:
                t_id = t.get('CompID')
                t_name = t.get('CompShortNameRu') or t.get('CompNameRu') or ''
                if t_id and t_name:
                    tournaments.append((t_id, t_name, sec_name))

    # Календари турниров — параллельно
    active = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        calendars = list(pool.map(
            lambda t: get_calendar_games(t[0], days_back, days_forward),
            tournaments
        ))

    for (t_id, t_name, sec_name), games in zip(tournaments, calendars):
        log(f"[i] {sec_name} / {t_name} ({t_id}): {len(games)} матчей")
        if not games:
            continue

        games_sorted = sort_games(games)
        nearest = games_sorted[0]
        active.append({
            'comp_id': t_id,
            'name': t_name,
            'section': sec_name,
            'games_count': len(games),
            'games': games_sorted,
            'nearest_date': nearest.get('GameDate', ''),
            'nearest_game': nearest,
        })

    active.sort(key=lambda x: x['games_count'], reverse=True)
    return active


def format_comps_list(active_comps):
    """Читаемый список активных турниров для CLI."""
    lines = []
    for c in active_comps:
        live = has_live_games(c)
        suffix = " (сейчас LIVE!)" if live else ""
        lines.append(
            f"{c['name']} ({c['section']}) — {c['games_count']} матчей, ближайший: {c['nearest_date']}{suffix}"
        )
    return lines


if __name__ == "__main__":
    import sys
    db = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    df = int(sys.argv[2]) if len(sys.argv) > 2 else 7

    print("=" * 50)
    print("   АКТИВНЫЕ ТУРНИРЫ БФБ")
    print("=" * 50)
    comps = discover_active_comps(db, df, verbose=True)
    if not comps:
        print("[-] Активных турниров не найдено. Расширьте диапазон дат.")
        sys.exit(0)

    print(f"\n[+] Найдено активных турниров: {len(comps)}\n")
    for i, line in enumerate(format_comps_list(comps)):
        cid = comps[i]['comp_id']
        print(f"  {i} -> {line} | ID: {cid}")
