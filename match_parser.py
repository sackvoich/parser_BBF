import pandas as pd
import sys

from api_client import get_online, get_play_log_raw, start_role, match_head_coach

# Часовой пояс соревнований БФБ (Минск, UTC+3) — фиксированный,
# чтобы время не «плыло» при деплое на серверы в UTC (Render).
from datetime import timezone, timedelta
MINSK_TZ = timezone(timedelta(hours=3))


def safe_int(val):
    """Безопасное приведение к int (защита от None и мусора)."""
    if val is None: return 0
    try:
        return int(val)
    except (ValueError, TypeError):
        return 0


def get_match_summary(game_id, data=None):
    """
    Извлекает общую информацию о матче (Match Header) из JSON-ответа GetOnline.

    Args:
        game_id: ID матча
        data: уже загруженный JSON GetOnline (опционально, чтобы не качать дважды)

    Returns:
        dict с полями: tournament, datetime, location, spectators, score_final,
                       score_periods, referees, commissioner, team_a, team_b
        или None при ошибке
    """
    import re
    from datetime import datetime as dt

    if data is None:
        data = get_online(game_id)
    if not data:
        print(f"[-] Ошибка при загрузке данных матча {game_id}")
        return None

    # === 1. Дата и время ===
    online = data.get('Online', {}) or {}

    def parse_ms_date(val):
        """Конвертирует /Date(1234567890000)/ в читаемую дату (время Минска, UTC+3)"""
        if not val:
            return None
        match = re.search(r'/Date\((-?\d+)\)/', str(val))
        if match:
            ts = int(match.group(1)) / 1000
            return dt.fromtimestamp(ts, tz=MINSK_TZ)
        return None
    
    game_date_raw = online.get('GameDate', '')
    game_time_raw = online.get('GameTime', '')
    
    # Парсим дату и время
    game_date_dt = parse_ms_date(game_date_raw)
    game_time_dt = parse_ms_date(game_time_raw)
    
    # Формируем строку
    if game_date_dt and game_time_dt:
        # Дата из GameDate, время из GameTime
        datetime_str = f"{game_date_dt.strftime('%d.%m.%Y')} {game_time_dt.strftime('%H:%M')}"
    elif game_date_dt:
        datetime_str = game_date_dt.strftime('%d.%m.%Y %H:%M')
    elif game_time_dt:
        datetime_str = game_time_dt.strftime('%d.%m.%Y %H:%M')
    else:
        # Пробуем взять строковые значения как fallback
        datetime_str = f"{str(game_date_raw)} {str(game_time_raw)}".strip()
    
    # === 2. Место проведения (город + арена) ===
    arena = online.get('ArenaRu', '') or online.get('Venue1', '')
    city = online.get('CityRu', '') or online.get('City', '')
    
    # Очищаем от лишних пробелов и запятых
    if arena:
        arena = str(arena).strip().rstrip(',').strip()
    if city:
        city = str(city).strip().rstrip(',').strip()
    
    if city and arena and city not in arena:
        location = f"{city}, {arena}"
    elif arena:
        location = arena
    elif city:
        location = city
    else:
        location = "Не указано"
    
    # === 3. Зрители ===
    attendance = online.get('Attendance')
    if attendance is None or attendance == 0:
        spectators = "Нет данных"
    else:
        spectators = str(attendance)
    
    # === 4. Турнир ===
    # Берём с верхнего уровня data, а не из Online
    comp_name = data.get('CompNameRu', '') or online.get('CompNameRu', '')
    league_name = data.get('LeagueNameRu', '') or online.get('LeagueNameRu', '')
    
    if comp_name and league_name:
        tournament = f"{league_name}, {comp_name}"
    elif league_name:
        tournament = league_name
    elif comp_name:
        tournament = comp_name
    else:
        tournament = "Не указано"
    
    # === 5. Команды (из OnlineTeams) ===
    team_a = "Команда 1"
    team_b = "Команда 2"
    team_a_id = None
    team_b_id = None
    
    for ot in data.get('OnlineTeams', []):
        team_num = ot.get('TeamNumber')
        team_name = (ot.get('TeamName2') or ot.get('TeamName1') or '').strip()
        team_city = ot.get('TeamCityRu', '') or ot.get('TeamRegionNameRu', '')
        full_name = f"{team_name} ({team_city})" if team_city else team_name
        
        if team_num == 1:
            team_a = full_name if full_name else "Команда 1"
            team_a_id = ot.get('TeamID')
        elif team_num == 2:
            team_b = full_name if full_name else "Команда 2"
            team_b_id = ot.get('TeamID')
    
    # === 6. Итоговый счёт ===
    # Сначала пробуем взять из Online (для LIVE матчей)
    score_a = online.get('ScoreA')
    score_b = online.get('ScoreB')
    
    # Если нет, берём из GameTeams (для завершённых матчей)
    if score_a is None or score_b is None:
        game_teams = data.get('GameTeams', [])
        if game_teams:
            # Ищем команду 1 и команду 2
            for gt in game_teams:
                if gt.get('TeamNumber') == 1:
                    score_a = gt.get('Score', 0)
                elif gt.get('TeamNumber') == 2:
                    score_b = gt.get('Score', 0)
    
    score_a = score_a or 0
    score_b = score_b or 0
    score_final = f"{score_a}:{score_b}"

    # === 7. Счёт по периодам ===
    periods_parts = []
    
    # Сначала пробуем взять из OnlinePeriods (если там есть ScoreA/ScoreB)
    for period in data.get('OnlinePeriods', []):
        p_num = period.get('PeriodNumber') or period.get('Period') or 0
        p_score_a = period.get('ScoreA') or period.get('Team1Score') or 0
        p_score_b = period.get('ScoreB') or period.get('Team2Score') or 0
        
        if p_num > 0 and (p_score_a or p_score_b):
            periods_parts.append(f"{p_score_a}:{p_score_b}")

    # Если OnlinePeriods пуст, пробуем взять из GameTeams[].Periods
    # ВАЖНО: ищем команды по TeamNumber, а не по порядку в массиве —
    # иначе при перестановке команд API счёт по периодам отзеркалится.
    if not periods_parts:
        gt_a, gt_b = None, None
        for gt in data.get('GameTeams', []) or []:
            if gt.get('TeamNumber') == 1:
                gt_a = gt
            elif gt.get('TeamNumber') == 2:
                gt_b = gt
        if gt_a is not None and gt_b is not None:
            periods_a = {p.get('Period'): p.get('Score') for p in gt_a.get('Periods', []) if p.get('Period')}
            periods_b = {p.get('Period'): p.get('Score') for p in gt_b.get('Periods', []) if p.get('Period')}

            all_periods = sorted(set(periods_a.keys()) | set(periods_b.keys()))
            for p_num in all_periods:
                s_a = periods_a.get(p_num, 0)
                s_b = periods_b.get(p_num, 0)
                periods_parts.append(f"{s_a}:{s_b}")

    # Если всё ещё нет, восстанавливаем из OnlinePlays
    if not periods_parts:
        online_plays = data.get('OnlinePlays', [])
        if online_plays:
            # Словарь: номер периода -> [накопительный_счёт_a, накопительный_счёт_b]
            period_cumulative = {}
            
            # Маппинг StartID -> TeamNumber
            starts_map = {}
            for s in data.get('OnlineStarts', []):
                if s.get('StartType') in [1, 2, 3]:  # Игроки
                    starts_map[s['StartID']] = s.get('TeamNumber', 0)
            
            curr_a, curr_b = 0, 0
            last_period = 1
            
            # Сортируем события по времени
            sorted_plays = sorted(online_plays, key=lambda x: (x.get('PlayPeriod', 0), x.get('PlaySecond', 0)))
            
            for play in sorted_plays:
                if play.get('SysStatus') != 1:
                    continue
                    
                play_type = play.get('PlayTypeID', 0)
                period = play.get('PlayPeriod', 1)
                
                # При смене периода сохраняем накопительный счёт на конец периода
                if period > last_period and last_period > 0:
                    if last_period not in period_cumulative:
                        period_cumulative[last_period] = [curr_a, curr_b]
                    last_period = period
                
                # Проверяем, было ли это взятие очков (type 1, 2, 3)
                if play_type in [1, 2, 3]:
                    start_id = play.get('StartID', 0)
                    team_num = starts_map.get(start_id, 0)
                    
                    if team_num == 1:
                        curr_a += play_type
                    elif team_num == 2:
                        curr_b += play_type
            
            # Сохраняем счёт последнего периода (финальный счёт)
            if last_period not in period_cumulative:
                period_cumulative[last_period] = [curr_a, curr_b]
            
            # Вычисляем счёт за каждый период (разница между периодами)
            prev_a, prev_b = 0, 0
            for p_num in sorted(period_cumulative.keys()):
                s_a = period_cumulative[p_num][0] - prev_a
                s_b = period_cumulative[p_num][1] - prev_b
                periods_parts.append(f"{s_a}:{s_b}")
                prev_a, prev_b = period_cumulative[p_num][0], period_cumulative[p_num][1]

    score_periods = ", ".join(periods_parts) if periods_parts else "—"
    
    # === 8. Судейская бригада (из OnlineStarts, StartType == 4) ===
    referees_list = []
    commissioner = None
    
    for start in data.get('OnlineStarts', []):
        if start.get('StartType') != 4:
            continue
        
        person_name = (start.get('PersonName2') or start.get('PersonName1') or '').strip()
        pos_id = start.get('PosID', 0)
        
        if pos_id in [101, 102, 103]:
            if person_name:
                referees_list.append(person_name)
        elif pos_id == 104:
            if person_name:
                commissioner = person_name
    
    referees_str = ", ".join(referees_list) if referees_list else "Не назначены"
    commissioner_str = commissioner if commissioner else "Не назначен"

    return {
        "tournament": tournament,
        "datetime": datetime_str,
        "location": location,
        "spectators": spectators,
        "score_final": score_final,
        "score_periods": score_periods,
        "referees": referees_str,
        "commissioner": commissioner_str,
        "team_a": team_a,
        "team_b": team_b,
        "team_a_id": team_a_id,
        "team_b_id": team_b_id,
        "game_status": data.get('GameStatus', 0)  # 0=запланирован, 1=завершён, 2=live
    }
    
def safe_split_shots(val):
    """Разбивает строку типа '3/8' на попадания и попытки"""
    if val is None or not isinstance(val, str) or '/' not in val:
        return 0, 0
    try:
        m, a = map(int, val.split('/'))
        return m, a
    except:
        return 0, 0

def compute_match_tables(game_id, roster_data=None, log_raw=None):
    """
    Считает статистику матча и возвращает (player_df, team_df) В ПАМЯТИ.
    Никакой записи/чтения с диска — сервер отдаёт JSON/CSV напрямую.

    Args:
        game_id: ID матча
        roster_data: уже загруженный GetOnline JSON (опционально)
        log_raw: уже загруженный текстовый лог (опционально)
    """
    if roster_data is None:
        roster_data = get_online(game_id)
    if not roster_data:
        return None, None
    if log_raw is None:
        log_raw = get_play_log_raw(game_id)

    teams_map = {1: "Команда 1", 2: "Команда 2"}
    for ot in roster_data.get('OnlineTeams', []) or []:
        if ot.get('TeamNumber', 0) > 0:
            name = (ot.get('TeamName2') or ot.get('TeamName1') or '').strip()
            if name:
                teams_map[ot['TeamNumber']] = name

    events = [e.split(',') for e in log_raw.split(';') if e and len(e.split(',')) > 8]

    if events:
        player_df, team_df = parse_from_log(events, roster_data, teams_map)
    else:
        player_df, team_df = parse_from_final_json(roster_data, teams_map)

    return player_df, team_df


def ultimate_match_parser(game_id):
    """CLI-обёртка: считает таблицы и сохраняет CSV на диск (для командной строки)."""
    print(f"--- Парсинг матча {game_id} ---")
    player_df, team_df = compute_match_tables(game_id)

    if player_df is not None:
        player_df.to_csv(f"match_{game_id}_players.csv", index=False, encoding='utf-8-sig')
        team_df.to_csv(f"match_{game_id}_teams_total.csv", index=False, encoding='utf-8-sig')
        print(f"--- Готово: match_{game_id}_players.csv и match_{game_id}_teams_total.csv ---")
    else:
        print(f"[-] Не удалось загрузить данные матча {game_id}")

def parse_from_log(events, roster_data, teams_map):
    """
    Реконструкция статистики из play-by-play лога.

    Исправлено:
    - фильтрация удалённых событий (SysStatus == 0)
    - сортировка по (период, время, PlayID)
    - стартовая пятёрка = первые 5 вышедших на площадку каждой команды (тип 8),
      а не весь ростер (StartType == 1 — это ВСЕ заявленные игроки)
    - минуты считаются в сквозном времени матча (учёт периода),
      незакрытые отрезки закрываются на границе периода и в конце матча
    """
    from api_client import parse_log_row
    from game_math import period_length_ds

    participants = {}
    for start in roster_data.get('OnlineStarts', []) or []:
        s_id = start.get('StartID')
        if not s_id or start.get('StartType') == 4:  # 4 = судьи
            continue
        participants[s_id] = {
            'Name': (start.get('PersonName2') or start.get('PersonName1') or '—').strip(),
            'No': start.get('DisplayNumber', ''),
            'Team': teams_map.get(start.get('TeamNumber'), "Unknown"),
            'TNum': start.get('TeamNumber'),
            'Role': start_role(start),
            'Stats': create_stats_obj(),
            'IsStarter': False,
            'last_in': None,   # сквозные децисекунды входа на площадку
        }

    team_entities = {1: {'Name': 'КОМАНДА', 'Stats': create_stats_obj()},
                     2: {'Name': 'КОМАНДА', 'Stats': create_stats_obj()}}
    on_court = {1: set(), 2: set()}
    plays_history = {}
    first_five = {1: [], 2: []}

    # === Нормализация, фильтрация и сортировка событий ===
    parsed = []
    for e in events:
        ev = parse_log_row(e)
        if ev is None or ev['SysStatus'] == 0:
            continue  # удалённые секретарём события не считаем
        parsed.append(ev)
    parsed.sort(key=lambda x: (x['PlayPeriod'], x['PlaySecond'], x['PlayID']))

    def abs_ds(period, time_ds):
        """Сквозные децисекунды матча (четверть 6000 дс, овертайм 3000 дс)."""
        if period <= 4:
            return (period - 1) * 6000 + time_ds
        return 24000 + (period - 5) * 3000 + time_ds

    def close_stint(p, end_abs_ds):
        """
        Закрывает отрезок на площадке (замена, конец периода/матча).
        last_in НЕ сбрасывает: если игрок остался на площадке через перерыв
        (в логе нет явного выхода во 2-й четверти), отрезок продолжается.
        """
        if p['last_in'] is not None and end_abs_ds > p['last_in']:
            p['Stats']['Secs'] += (end_abs_ds - p['last_in']) / 10
            p['last_in'] = end_abs_ds

    last_period = None
    last_abs = 0

    for ev in parsed:
        period = ev['PlayPeriod']
        time_ds = ev['PlaySecond']
        s_id = ev['StartID']
        parent_id = ev['ParentPlayID'] or 0
        type_id = ev['PlayTypeID']
        p_id = ev['PlayID']

        # === Граница периода: фиксируем отыгранное время до конца периода.
        # Игроки остаются «на площадке» (on_court не чистим) — перерыв не входит
        # в игровое время, отрезок продолжится со старта нового периода. ===
        if last_period is not None and period != last_period:
            boundary = abs_ds(last_period, period_length_ds(last_period))
            for tn in (1, 2):
                for sid in on_court[tn]:
                    close_stint(participants[sid], boundary)
        last_period = period

        cur_abs = abs_ds(period, time_ds)
        last_abs = max(last_abs, cur_abs)

        t_num = participants[s_id]['TNum'] if s_id in participants else (s_id if s_id in (1, 2) else 0)
        if t_num == 0:
            continue
        plays_history[p_id] = {'type': type_id, 'team': t_num}
        st = participants[s_id]['Stats'] if s_id in participants else team_entities[t_num]['Stats']

        if type_id == 8 and s_id in participants:
            # Выход на площадку
            on_court[t_num].add(s_id)
            participants[s_id]['last_in'] = cur_abs
            # Реальная стартовая пятёрка: первые 5 уникальных вышедших за матч
            if s_id not in first_five[t_num] and len(first_five[t_num]) < 5:
                first_five[t_num].append(s_id)
                participants[s_id]['IsStarter'] = True
        elif type_id == 9 and s_id in participants:
            # Уход с площадки
            if s_id in on_court[t_num]:
                on_court[t_num].remove(s_id)
                close_stint(participants[s_id], cur_abs)

        if type_id == 1: st['Pts']+=1; st['FTM']+=1; st['FTA']+=1; update_pm(on_court, 1, t_num, participants)
        elif type_id == 2: st['Pts']+=2; st['2PM']+=1; st['2PA']+=1; update_pm(on_court, 2, t_num, participants)
        elif type_id == 3: st['Pts']+=3; st['3PM']+=1; st['3PA']+=1; update_pm(on_court, 3, t_num, participants)
        elif type_id == 4: st['FTA']+=1
        elif type_id == 5: st['2PA']+=1
        elif type_id == 6: st['3PA']+=1
        elif type_id == 25: st['AST']+=1
        elif type_id == 26: st['STL']+=1
        elif type_id == 27: st['BLK']+=1
        elif type_id == 28:
            if parent_id in plays_history and plays_history[parent_id]['team'] == t_num: st['ORB']+=1
            else: st['DRB']+=1
        elif type_id in [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 47]: st['TOV']+=1
        elif 40 <= type_id <= 46: st['PF']+=1
        elif 50 <= type_id <= 54: st['FC']+=1

    # === Конец матча: закрываем незакрытые отрезки (доиграл до сирены) ===
    if last_period is not None:
        # Для LIVE берём максимум из последнего события и конца периода не берём —
        # матч ещё идёт; для завершённых закрываем по последнему событию.
        game_status = roster_data.get('GameStatus', 0)
        if game_status == 1:
            end_abs = abs_ds(last_period, period_length_ds(last_period))
        else:
            end_abs = last_abs
        for tn in (1, 2):
            for sid in list(on_court[tn]):
                close_stint(participants[sid], end_abs)

    # На протоколе — игроки и главный тренер. Ассистенты участвуют в расчёте
    # командных итогов (их фолы/события), но в таблицу не выводятся.
    p_rows = [format_row(p, p['Name'], p['Role'], p['Team'], p['No'], p.get('IsStarter', False))
              for p in participants.values() if p['Role'] != 'Ассистент тренера']
    t_rows = []
    for tn in [1, 2]:
        team_p_stats = [p['Stats'] for p in participants.values() if p['TNum'] == tn]
        total_st = create_stats_obj()
        for s in team_p_stats + [team_entities[tn]['Stats']]:
            for k in total_st: total_st[k] += s[k]
        t_rows.append(format_row({'Stats': total_st}, "ИТОГО", "TEAM", teams_map[tn], "", False))
    return pd.DataFrame(p_rows), pd.DataFrame(t_rows)

def parse_from_final_json(data, teams_map):
    """
    Архивный режим: статистика из GameTeams.

    Тренер в таблице протокола — главный тренер ЭТОГО матча (OnlineStarts,
    PosID 1000), ровно то, что подписано на официальном протоколе сайта.
    Ассистенты на протоколе не выводятся. Если главный тренер не назначен —
    строки тренера нет (как на сайте).
    GameTeams[].Coach НЕ используется: это сезонный тренер команды.
    """
    p_res, t_res = [], []
    game_teams = data.get('GameTeams', [])
    if not game_teams: return None, None

    for gt in game_teams:
        t_name = (gt.get('TeamName', {}).get('CompTeamShortNameRu') or 'Unknown').strip()
        for p in gt.get('Players', []):
            p_res.append(map_final_json_row(p, t_name, 'Игрок'))

        head = match_head_coach(data, gt.get('TeamNumber'))
        if head:
            name = (head.get('PersonName2') or head.get('PersonName1') or '—').strip()
            p_res.append(format_row({'Stats': create_stats_obj()}, name, start_role(head), t_name,
                                    head.get('DisplayNumber', ''), False))
        
        # Команда ИТОГО (Safe access)
        t_res.append({
            'Команда': t_name, 'Очки': safe_int(gt.get('Points')),
            '2-очк': gt.get('Shots2', '0/0'), '3-очк': gt.get('Shots3', '0/0'), 'ШБ': gt.get('Shots1', '0/0'),
            'Подборы (O/D/T)': f"{safe_int(gt.get('OffRebound'))}/{safe_int(gt.get('DefRebound'))}/{safe_int(gt.get('Rebound'))}",
            'ГП': safe_int(gt.get('Assist')), 'ПХ': safe_int(gt.get('Steal')), 'ПТ': safe_int(gt.get('Turnover')),
            'БШ': safe_int(gt.get('Blocks')), 'Ф': safe_int(gt.get('Foul')), 'КПИ': safe_int(gt.get('Efficiency'))
        })
    return pd.DataFrame(p_res), pd.DataFrame(t_res)

def create_stats_obj():
    return {'Pts':0, '2PM':0, '2PA':0, '3PM':0, '3PA':0, 'FTM':0, 'FTA':0, 'ORB':0, 'DRB':0, 'AST':0, 'STL':0, 'TOV':0, 'BLK':0, 'PF':0, 'FC':0, 'PM':0, 'Secs':0}

def format_row(p, name, role, team, no, is_starter=False):
    s = p['Stats']
    pts, orb, drb = safe_int(s.get('Pts')), safe_int(s.get('ORB')), safe_int(s.get('DRB'))
    ast, stl, blk, tov, pf, fs = safe_int(s.get('AST')), safe_int(s.get('STL')), safe_int(s.get('BLK')), safe_int(s.get('TOV')), safe_int(s.get('PF')), safe_int(s.get('FC'))
    m_fg = (safe_int(s.get('2PA')) + safe_int(s.get('3PA'))) - (safe_int(s.get('2PM')) + safe_int(s.get('3PM')))
    m_ft = safe_int(s.get('FTA')) - safe_int(s.get('FTM'))
    eff = (pts + (orb + drb) + ast + stl + blk + fs) - (max(0, m_fg) + max(0, m_ft) + tov + pf)
    return {
        'Команда': team, 'Имя': name, '№': no, 'Роль': role,
        'Старт': '+' if is_starter else '-',
        'Мин': f"{safe_int(s.get('Secs'))//60:02d}:{safe_int(s.get('Secs'))%60:02d}",
        'Очки': pts, '2-очк': f"{s.get('2PM')}/{s.get('2PA')}", '3-очк': f"{s.get('3PM')}/{s.get('3PA')}",
        'ШБ': f"{s.get('FTM')}/{s.get('FTA')}", 'Подборы (O/D/T)': f"{orb}/{drb}/{orb+drb}",
        'ГП': ast, 'ПХ': stl, 'ПТ': tov, 'БШ': blk, 'Ф': pf, 'ФС': fs, '+/-': safe_int(s.get('PM')), 'КПИ': eff
    }

def map_final_json_row(p, team, role):
    m2, a2 = safe_split_shots(p.get('Shots2'))
    m3, a3 = safe_split_shots(p.get('Shots3'))
    m1, a1 = safe_split_shots(p.get('Shots1'))
    pts, trb, ast, stl = safe_int(p.get('Points')), safe_int(p.get('Rebound')), safe_int(p.get('Assist')), safe_int(p.get('Steal'))
    blk, tov, pf, fs = safe_int(p.get('Blocks')), safe_int(p.get('Turnover')), safe_int(p.get('Foul')), safe_int(p.get('OpponentFoul'))
    m_fg = (a2 + a3) - (m2 + m3)
    m_ft = a1 - m1
    eff = (pts + trb + ast + stl + blk + fs) - (max(0, m_fg) + max(0, m_ft) + tov + pf)
    is_starter = p.get('IsStart', False) or p.get('StartMark') == '+'
    starter_mark = '+' if is_starter else '-'
    return {
        'Команда': team, 'Имя': f"{p.get('LastNameRu', '')} {p.get('FirstNameRu', '')}".strip(),
        '№': p.get('PlayerNumber', ''), 'Роль': role,
        'Старт': starter_mark,
        'Мин': p.get('PlayedTime', '0:00'),
        'Очки': pts, '2-очк': p.get('Shots2', '0/0'), '3-очк': p.get('Shots3', '0/0'), 'ШБ': p.get('Shots1', '0/0'),
        'Подборы (O/D/T)': f"{safe_int(p.get('OffRebound'))}/{safe_int(p.get('DefRebound'))}/{trb}",
        'ГП': ast, 'ПХ': stl, 'ПТ': tov, 'БШ': blk, 'Ф': pf, 'ФС': fs, '+/-': safe_int(p.get('PlusMinus')), 'КПИ': eff
    }

def update_pm(on_court, pts, scoring_team, participants):
    for t_num, squad in on_court.items():
        for sid in squad:
            if sid in participants:
                if t_num == scoring_team: participants[sid]['Stats']['PM'] += pts
                else: participants[sid]['Stats']['PM'] -= pts

if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "1016420"
    ultimate_match_parser(target)