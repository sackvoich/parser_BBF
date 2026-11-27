"""
Чистая математика хода матча — БЕЗ matplotlib и тяжёлых зависимостей.

Используется сервером для интерактивных графиков (Chart.js на клиенте).
Рисование PNG осталось в game_tracker.py (только для CLI).
"""
from typing import Optional

from api_client import get_online, get_play_log_rows

# Длительность периода в децисекундах: четверть 10 мин, овертайм 5 мин
PERIOD_LENGTH_DS_REGULAR = 6000
PERIOD_LENGTH_DS_OVERTIME = 3000


def get_event_abs_time(period: int, time_ds: int) -> float:
    """
    Превращает децисекунды периода в сквозные минуты матча.

    ВНИМАНИЕ: в минуте ВСЕГДА 600 децисекунд — и в четверти, и в овертайме.
    Овертайм короче (5 минут = 3000 дс), но масштаб времени тот же.
    """
    if period <= 4:
        return (period - 1) * 10 + (time_ds / 600)
    return 40 + (period - 5) * 5 + (time_ds / 600)


def period_length_ds(period: int) -> int:
    """Длительность периода в децисекундах."""
    return PERIOD_LENGTH_DS_REGULAR if period <= 4 else PERIOD_LENGTH_DS_OVERTIME


def fetch_game_data(game_id: str) -> Optional[dict]:
    """Загружает данные матча (через общий кэширующий клиент)."""
    return get_online(game_id)


def fetch_play_log(game_id: str) -> list:
    """Загружает play-by-play лог из запасного эндпоинта (с кэшем)."""
    return get_play_log_rows(game_id)


def extract_events(r_json: dict, game_id: str) -> tuple:
    """
    Извлекает события из JSON или загружает из лога.

    Returns:
        (events_list, starts_map, team1_name, team2_name)
    """
    # Названия команд ищем по TeamNumber, а не по индексам массива
    team1_name, team2_name = "Команда 1", "Команда 2"
    for ot in r_json.get('OnlineTeams', []) or []:
        name = (ot.get('TeamName2') or ot.get('TeamName1') or '').strip()
        if not name:
            continue
        if ot.get('TeamNumber') == 1:
            team1_name = name
        elif ot.get('TeamNumber') == 2:
            team2_name = name

    # Маппинг: StartID -> Номер команды
    starts = {s['StartID']: s['TeamNumber'] for s in r_json.get('OnlineStarts', []) or []}

    events_list = r_json.get('OnlinePlays', []) or []
    if not events_list:
        events_list = fetch_play_log(game_id)

    return events_list, starts, team1_name, team2_name


def process_score_events(events: list, starts: dict) -> Optional[dict]:
    """
    Обрабатывает события набора очков и строит прогрессии.

    Returns:
        dict с данными для графиков или None если событий нет
    """
    time_points = [0]
    score_a = [0]
    score_b = [0]
    lead_margin = [0]
    curr_a, curr_b = 0, 0

    events_sorted = sorted(
        events,
        key=lambda x: (x.get('PlayPeriod', 0), x.get('PlaySecond', 0), x.get('PlayID', 0))
    )

    for ev in events_sorted:
        if ev.get('SysStatus') == 0:
            continue  # Пропускаем удалённые секретарём события

        type_id = ev.get('PlayTypeID', 0)
        if type_id in (1, 2, 3):
            pts = type_id
            t_num = starts.get(ev.get('StartID'), 0)

            if t_num == 1:
                curr_a += pts
            elif t_num == 2:
                curr_b += pts
            else:
                continue

            abs_t = get_event_abs_time(ev.get('PlayPeriod', 1), ev.get('PlaySecond', 0))

            time_points.append(abs_t)
            score_a.append(curr_a)
            score_b.append(curr_b)
            lead_margin.append(curr_a - curr_b)

    if len(time_points) < 2:
        return None

    return {
        'time_points': time_points,
        'score_a': score_a,
        'score_b': score_b,
        'lead_margin': lead_margin,
    }
