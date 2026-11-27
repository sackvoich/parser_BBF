import pandas as pd
import sys

from api_client import get_online, get_play_log_rows
from game_math import period_length_ds

# Типы фолов
FOUL_MAP = {
    40: "P (Личный)", 41: "U (Неспортивный)", 42: "T (Технический игроку)",
    43: "D (Дисквалифицирующий)", 44: "C (Технический тренеру)",
    45: "B (Технический скамейке)", 46: "F (Обоюдный/Драка)"
}


def parse_fouls(game_id, verbose=True, data=None):
    """
    Парсит фолы матча и возвращает DataFrame.

    Время — ОБРАТНЫЙ отсчёт до конца периода (как на табло и в play-by-play),
    чтобы фол в PBP и в таблице фолов имел одинаковое время.

    Args:
        game_id: ID матча
        verbose: печать прогресса
        data: уже загруженный GetOnline JSON (опционально)

    Returns:
        pd.DataFrame или None
    """
    if verbose:
        print(f"--- Парсинг фолов матча {game_id} ---")

    r_data = data if data is not None else get_online(game_id)
    if not r_data:
        if verbose:
            print(f"[-] Не удалось загрузить данные матча {game_id}")
        return None

    # Названия команд
    teams = {1: "Команда 1", 2: "Команда 2"}
    for ot in r_data.get('OnlineTeams', []) or []:
        if ot.get('TeamNumber', 0) > 0:
            name = (ot.get('TeamName2') or ot.get('TeamName1') or '').strip()
            if name:
                teams[ot['TeamNumber']] = name

    # Участники: игроки и тренеры (судьи StartType == 4 исключаются)
    participants = {}
    for s in r_data.get('OnlineStarts', []) or []:
        s_id = s.get('StartID')
        if not s_id or s.get('StartType') == 4:
            continue
        participants[s_id] = {
            'Name': (s.get('PersonName2') or s.get('PersonName1') or "—").strip(),
            'Team': teams.get(s.get('TeamNumber'), "—"),
            'No': s.get('DisplayNumber', ''),
            'Role': 'Игрок' if s.get('StartType') == 1 else 'Тренер'
        }

    # События: сначала из JSON (архив), иначе из текстового лога (LIVE)
    events_list = list(r_data.get('OnlinePlays', []) or [])
    if not events_list:
        events_list = get_play_log_rows(game_id)

    if not events_list:
        if verbose:
            print("[-] Данных о ходе игры нет.")
        return None

    events_sorted = sorted(
        events_list,
        key=lambda x: (x.get('PlayPeriod', 0), x.get('PlaySecond', 0), x.get('PlayID', 0))
    )

    fouls_report = []
    for ev in events_sorted:
        if ev.get('SysStatus') == 0:
            continue

        type_id = ev.get('PlayTypeID')
        if type_id and 40 <= type_id <= 46:
            s_id = ev.get('StartID') or 0
            if s_id in participants:
                who = participants[s_id]
            elif s_id in (1, 2):
                # Командный фол (скамейка и т.п.) — StartID = номер команды
                who = {'Name': '—', 'Team': teams.get(s_id, f'Команда {s_id}'), 'No': '', 'Role': 'Команда'}
            else:
                who = {'Name': '—', 'Team': '—', 'No': '', 'Role': '—'}

            period = ev.get('PlayPeriod', 1)
            time_ds = ev.get('PlaySecond', 0)
            # Обратный отсчёт до конца периода — единый стандарт с PBP
            rem = max(0, period_length_ds(period) - time_ds)
            mins = rem // 600
            secs = (rem % 600) // 10

            fouls_report.append({
                'Период': period,
                'Время': f"{mins:02d}:{secs:02d}",
                'Команда': who['Team'],
                '№': who['No'],
                'Имя': who['Name'],
                'Роль': who['Role'],
                'Тип фола': FOUL_MAP.get(type_id, f"Фол ({type_id})")
            })

    if not fouls_report:
        if verbose:
            print("Фолов не найдено.")
        return None

    return pd.DataFrame(fouls_report)


def save_fouls_to_csv(df, game_id, verbose=True):
    """CLI-обёртка: сохраняет DataFrame с фолами в CSV файл."""
    if df is None or df.empty:
        return None

    filename = f"match_{game_id}_fouls.csv"
    df.to_csv(filename, index=False, encoding='utf-8-sig')

    if verbose:
        print(f"[+] Найдено фолов: {len(df)}. Файл: {filename}")

    return filename


def parse_all_fouls(game_id, verbose=True):
    """CLI: парсит фолы и сохраняет в CSV."""
    df = parse_fouls(game_id, verbose=verbose)
    if df is not None:
        save_fouls_to_csv(df, game_id, verbose=verbose)


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "1016460"
    parse_all_fouls(target)
