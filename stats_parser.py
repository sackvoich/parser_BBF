import re
import pandas as pd

from api_client import get_json


def safe_filename(name):
    """Безопасное имя файла/URL: убираем всё, кроме букв, цифр, дефиса и подчёркивания."""
    cleaned = re.sub(r'[^\w\-]+', '_', str(name), flags=re.UNICODE).strip('_')
    return cleaned or 'tournament'


def _parse_score(score_str):
    """'85:60' -> (85, 60) или None."""
    try:
        a, b = str(score_str).split(':')
        return int(a), int(b)
    except (ValueError, AttributeError):
        return None


def _is_forfeit_loss(s_own, s_opp):
    """Поражение с неявкой / техническим поражением: стандартные счета 0:20 или 0:2."""
    return s_own == 0 and s_opp in (20, 2)


def compute_standings(comp_id, stage_name="tournament"):
    """
    Считает турнирную таблицу и шахматку В ПАМЯТИ.

    Returns:
        (df_standings, df_matrix) или (None, None)

    Правила:
    - победа +2, поражение +1, неявка/тех. поражение — 0 очков проигравшему
    - при равенстве очков: сначала личные встречи, затем общая разница
    - шахматка индексируется по TeamID (дубли названий не ломают матрицу),
      счёт в обратной ячейке зеркалится (s2:s1)
    """
    standings_data = get_json(f"Widget/CompTeamResults/{comp_id}", {'format': 'json', 'lang': 'ru'})
    if not isinstance(standings_data, list) or not standings_data:
        print(f"[-] Ошибка загрузки турнирки {comp_id}")
        return None, None

    cross_data = get_json(f"Widget/CrossTable/{comp_id}", {'format': 'json', 'lang': 'ru'})
    if not isinstance(cross_data, list):
        print(f"[-] Ошибка загрузки шахматки {comp_id}")
        return None, None

    # === 1. Команды ===
    display_names = {}    # t_id -> имя с городом (уникализируется при дублях)
    stats = {}
    team_order_ids = []

    for item in standings_data:
        t_id = item['TeamID']
        t_info = item.get('CompTeamName', {}) or {}
        t_name = (t_info.get('CompTeamShortNameRu') or t_info.get('CompTeamNameRu') or "Unknown").strip()
        city = t_info.get('CompTeamRegionNameRu', '')
        full = f"{t_name} ({city})" if city else t_name

        display_names[t_id] = full
        team_order_ids.append(t_id)
        stats[t_id] = {'И': 0, 'В': 0, 'П': 0, 'Забито': 0, 'Пропущено': 0, 'Очки': 0}

    # Уникализация отображаемых имён (две команды с одинаковым именем+городом)
    seen = {}
    for t_id in team_order_ids:
        name = display_names[t_id]
        if name in seen:
            seen[name] += 1
            display_names[t_id] = f"{name} #{seen[name]}"
        else:
            seen[name] = 1

    # === 2. Игры: считаем таблицу + собираем личные встречи ===
    processed = set()
    h2h_points = {}   # (tid_a, tid_b) -> очки a в личных встречах
    h2h_diff = {}     # (tid_a, tid_b) -> разница a в личных встречах

    for game in cross_data:
        g_id = game.get('GameID')
        if g_id in processed:
            continue
        processed.add(g_id)

        if game.get('WinTeam', 0) == 0:
            continue
        t1, t2 = game.get('Team1id'), game.get('Team2id')
        parsed = _parse_score(game.get('Score'))
        if parsed is None or t1 not in stats or t2 not in stats:
            continue
        s1, s2 = parsed

        for tid, opp, s_own, s_opp, is_win in (
            (t1, t2, s1, s2, game['WinTeam'] == 1),
            (t2, t1, s2, s1, game['WinTeam'] == 2),
        ):
            ts = stats[tid]
            ts['И'] += 1
            ts['Забито'] += s_own
            ts['Пропущено'] += s_opp
            if is_win:
                ts['В'] += 1
                pts = 2
            else:
                ts['П'] += 1
                pts = 0 if _is_forfeit_loss(s_own, s_opp) else 1
            ts['Очки'] += pts

            h2h_points[(tid, opp)] = h2h_points.get((tid, opp), 0) + pts
            h2h_diff[(tid, opp)] = h2h_diff.get((tid, opp), 0) + (s_own - s_opp)

    # === 3. Таблица с тай-брейками ===
    rows = []
    for t_id in team_order_ids:
        ts = stats[t_id]
        rows.append({
            '_tid': t_id,
            'Команда': display_names[t_id],
            'И': ts['И'], 'В': ts['В'], 'П': ts['П'],
            'Забито': ts['Забито'], 'Пропущено': ts['Пропущено'],
            'Очки': ts['Очки'],
            '+/-': ts['Забито'] - ts['Пропущено'],
            '%': round(ts['В'] / ts['И'] * 100) if ts['И'] > 0 else 0,
        })

    # Группируем по очкам; внутри группы — личные встречи, потом общая разница
    rows.sort(key=lambda r: (-r['Очки'], -r['+/-']))
    final_rows = []
    i = 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j]['Очки'] == rows[i]['Очки']:
            j += 1
        group = rows[i:j]
        if len(group) > 1:
            ids = {r['_tid'] for r in group}

            def h2h_key(r):
                tid = r['_tid']
                pts = sum(h2h_points.get((tid, o), 0) for o in ids if o != tid)
                diff = sum(h2h_diff.get((tid, o), 0) for o in ids if o != tid)
                return (-pts, -diff, -r['+/-'])

            group.sort(key=h2h_key)
        final_rows.extend(group)
        i = j

    df_s = pd.DataFrame([{k: v for k, v in r.items() if k != '_tid'} for r in final_rows])
    df_s.insert(0, 'Место', range(1, len(df_s) + 1))

    # === 4. Шахматка: индекс по ID, зеркальный счёт, переименование в конце ===
    order_ids = [r['_tid'] for r in final_rows]
    matrix = pd.DataFrame("", index=order_ids, columns=order_ids, dtype=object)
    for t in order_ids:
        matrix.loc[t, t] = "---"

    processed.clear()
    for game in cross_data:
        g_id = game.get('GameID')
        if g_id in processed:
            continue
        processed.add(g_id)

        t1, t2 = game.get('Team1id'), game.get('Team2id')
        if t1 not in matrix.index or t2 not in matrix.index:
            continue

        h_flag = game.get('HomeTeam', 1)
        if game.get('WinTeam', 0) > 0:
            parsed = _parse_score(game.get('Score'))
            if parsed is None:
                continue
            s1, s2 = parsed
            score_fwd = f"{s1}:{s2}"
            score_rev = f"{s2}:{s1}"   # зеркалим для обратной ячейки!
        else:
            score_fwd = score_rev = f"({game.get('GameDate', '')})"

        matrix.loc[t1, t2] = (str(matrix.loc[t1, t2]) + "\n" + score_fwd + (" д" if h_flag == 1 else " г")).strip()
        matrix.loc[t2, t1] = (str(matrix.loc[t2, t1]) + "\n" + score_rev + (" г" if h_flag == 1 else " д")).strip()

    # Переименовываем индексы/колонки в отображаемые имена (порядок таблицы сохранён)
    rename = {t_id: display_names[t_id] for t_id in order_ids}
    matrix = matrix.rename(index=rename, columns=rename)

    return df_s, matrix


def run_stats_calculation(comp_id, stage_name="tournament"):
    """CLI-обёртка: считает и сохраняет CSV на диск."""
    df_s, matrix = compute_standings(comp_id, stage_name)
    if df_s is None:
        return False

    safe_name = safe_filename(stage_name)
    df_s.to_csv(f"standings_{comp_id}_{safe_name}.csv", index=False, encoding='utf-8-sig')
    matrix.to_csv(f"crosstable_{comp_id}_{safe_name}.csv", encoding='utf-8-sig')
    return True
