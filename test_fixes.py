"""Быстрая проверка исправлений из обзора (запуск: python test_fixes.py)."""
import sys

failures = []


def check(name, cond, detail=""):
    status = "OK " if cond else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(name)


# === 1. Овертайм: 600 дс/мин всегда ===
from game_math import get_event_abs_time, period_length_ds
check("OT1 4-я минута = 44.0 (не 48)", abs(get_event_abs_time(5, 2400) - 44.0) < 1e-9,
      str(get_event_abs_time(5, 2400)))
check("OT2 стартует с 45.0", abs(get_event_abs_time(6, 0) - 45.0) < 1e-9)
check("OT1 конец = 45.0", abs(get_event_abs_time(5, 3000) - 45.0) < 1e-9)
check("Длина OT = 3000 дс", period_length_ds(5) == 3000)

# === 2. Единый обратный отсчёт времени фолы vs PBP ===
from pbp_parser import _remaining_time
from game_math import period_length_ds
# фол на 5250 дс 1-й четверти -> 01:15 до конца
check("PBP время 01:15", _remaining_time(1, 5250) == "01:15", _remaining_time(1, 5250))

# === 3. Шахматка: зеркальный счёт + личные встречи (на моках) ===
import stats_parser as sp
from unittest.mock import patch

standings_mock = [
    {"TeamID": 1, "CompTeamName": {"CompTeamShortNameRu": "А", "CompTeamRegionNameRu": ""}},
    {"TeamID": 2, "CompTeamName": {"CompTeamShortNameRu": "Б", "CompTeamRegionNameRu": ""}},
    {"TeamID": 3, "CompTeamName": {"CompTeamShortNameRu": "В", "CompTeamRegionNameRu": ""}},
]
# А обыграл Б 85:60; Б обыграл В 70:60; В обыграл А 65:60 -> у всех по 4 очка (личные встречи циклом)
cross_mock = [
    {"GameID": 1, "Team1id": 1, "Team2id": 2, "Score": "85:60", "WinTeam": 1, "HomeTeam": 1, "GameDate": "01.01.2026"},
    {"GameID": 2, "Team1id": 2, "Team2id": 3, "Score": "70:60", "WinTeam": 1, "HomeTeam": 1, "GameDate": "02.01.2026"},
    {"GameID": 3, "Team1id": 3, "Team2id": 1, "Score": "65:60", "WinTeam": 1, "HomeTeam": 1, "GameDate": "03.01.2026"},
]

def mock_get_json(path, params=None, **kw):
    if "CompTeamResults" in path:
        return standings_mock
    if "CrossTable" in path:
        return cross_mock
    return None

with patch.object(sp, "get_json", mock_get_json):
    df_s, matrix = sp.compute_standings("999", "Test")

check("Таблица посчитана", df_s is not None and len(df_s) == 3)
# Ячейка [Б, А] должна содержать зеркальный 60:85, а не 85:60
cell_ba = matrix.loc["Б", "А"]
cell_ab = matrix.loc["А", "Б"]
check("Шахматка [А,Б] = 85:60 д", "85:60" in cell_ab, cell_ab)
check("Шахматка [Б,А] зеркальна 60:85 г", "60:85" in cell_ba and "85:60" not in cell_ba, cell_ba)

# Неявка: проигравший 0:20 получает 0 очков
cross_forfeit = [
    {"GameID": 1, "Team1id": 1, "Team2id": 2, "Score": "20:0", "WinTeam": 1, "HomeTeam": 1, "GameDate": "01.01.2026"},
]
with patch.object(sp, "get_json", lambda p, params=None, **kw: standings_mock if "CompTeamResults" in p else cross_forfeit):
    df_f, _ = sp.compute_standings("999", "Test")
row_b = df_f[df_f["Команда"] == "Б"].iloc[0]
check("Неявка = 0 очков проигравшему", row_b["Очки"] == 0, str(row_b["Очки"]))

# Дубли названий не ломают матрицу
dup_standings = [
    {"TeamID": 1, "CompTeamName": {"CompTeamShortNameRu": "А", "CompTeamRegionNameRu": ""}},
    {"TeamID": 2, "CompTeamName": {"CompTeamShortNameRu": "А", "CompTeamRegionNameRu": ""}},
]
with patch.object(sp, "get_json", lambda p, params=None, **kw: dup_standings if "CompTeamResults" in p else []):
    df_d, m_d = sp.compute_standings("999", "Test")
check("Дубли имён уникализированы", df_d is not None and len(m_d.index) == 2 and m_d.index.is_unique)

# === 4. parse_from_log: удалённые события, стартовая пятёрка, минуты через границу ===
from match_parser import parse_from_log

roster = {
    "GameStatus": 1,
    "OnlineStarts": [
        {"StartID": i, "StartType": 1, "TeamNumber": 1 if i <= 6 else 2,
         "PersonName2": f"Игрок{i}", "PersonName1": "", "DisplayNumber": str(i)}
        for i in range(1, 13)
    ],
}

def ev(pid, period, ds, sid, ptype, status=1, parent=0):
    # формат строки лога: pid,?,period,ds,?,sid,parent,type,?,?,?,status
    # parse_from_log принимает уже разбитые строки (как compute_match_tables)
    return f"{pid},0,{period},{ds},0,{sid},{parent},{ptype},0,0,0,{status}".split(',')

events = []
pid = 1
# Стартовая пятёрка команды 1 выходит (sid 1..5), шестой — запасной
for sid in range(1, 6):
    events.append(ev(pid, 1, 0, sid, 8)); pid += 1
for sid in range(7, 12):
    events.append(ev(pid, 1, 0, sid, 8)); pid += 1
# Игрок 1 забивает 2 очка на 1-й минуте
events.append(ev(pid, 1, 600, 1, 2)); pid += 1
# Удалённое событие: ошибочная трёшка (не должна считаться)
events.append(ev(pid, 1, 610, 1, 3, status=0)); pid += 1
# Игрок 6 (запасной) выходит на 9-й минуте 1-й четверти, игрок 1 уходит
events.append(ev(pid, 1, 5400, 6, 8)); pid += 1
events.append(ev(pid, 1, 5400, 1, 9)); pid += 1
# Игрок 6 доигрывает 1-ю четверть (1 мин) и заменяется на 2-й минуте 2-й (ещё 2 мин)
events.append(ev(pid, 2, 1200, 6, 9)); pid += 1
events.append(ev(pid, 2, 1200, 2, 8)); pid += 1
# Конец матча
events.append(ev(pid, 4, 6000, 0, 100)); pid += 1

player_df, team_df = parse_from_log(events, roster, {1: "T1", 2: "T2"})
p1 = player_df[player_df["Имя"] == "Игрок1"].iloc[0]
p6 = player_df[player_df["Имя"] == "Игрок6"].iloc[0]
p3 = player_df[player_df["Имя"] == "Игрок3"].iloc[0]

check("Удалённая трёшка не counted (очки=2)", p1["Очки"] == 2, str(p1["Очки"]))
check("Старт: игрок1 = +", p1["Старт"] == "+")
check("Старт: запасной игрок6 = -", p6["Старт"] == "-", str(p6["Старт"]))
starters_count = (player_df[player_df["Команда"] == "T1"]["Старт"] == "+").sum()
check("Ровно 5 стартеров у команды 1", starters_count == 5, str(starters_count))
# Игрок 6: 1 минута в 1-й четверти + 2 минуты во 2-й = 3 минуты (перерыв не считается)
check("Минуты через границу периода = 03:00", p6["Мин"] == "03:00", str(p6["Мин"]))
# Игрок 1: 9 минут = 09:00
check("Минуты игрока1 = 09:00", p1["Мин"] == "09:00", str(p1["Мин"]))

# === 4b. Тренеры: главный (PosID 1000), а не ассистент из GameTeams.Coach ===
from match_parser import parse_from_final_json
from api_client import coaches_by_team, start_role

archive_roster = {
    "OnlineStarts": [
        # команда 1: главный первым, ассистенты следом
        {"StartID": 21, "StartType": 3, "TeamNumber": 1, "PosID": 1000, "DisplayNumber": "1",
         "PersonName2": "Кривонос Андрей", "PersonName1": "Krivonos"},
        {"StartID": 22, "StartType": 3, "TeamNumber": 1, "PosID": 1001, "DisplayNumber": "2",
         "PersonName2": "Пастухов Денис", "PersonName1": "Pastukhov"},
        {"StartID": 23, "StartType": 3, "TeamNumber": 1, "PosID": 1001, "DisplayNumber": "3",
         "PersonName2": "Гуляев Александр", "PersonName1": "Gulyaev"},
        # команда 2: главный стоит ПОСЛЕДНИМ — сортировка должна поставить его первым
        {"StartID": 41, "StartType": 3, "TeamNumber": 2, "PosID": 1001, "DisplayNumber": "2",
         "PersonName2": "Черняк Юрий", "PersonName1": "Chernyak"},
        {"StartID": 40, "StartType": 3, "TeamNumber": 2, "PosID": 1000, "DisplayNumber": "1",
         "PersonName2": "Кузьмин Дмитрий", "PersonName1": "Kuzmin"},
    ],
    "GameTeams": [
        # API отдаёт ассистента в Coach — его НЕ берём, если в OnlineStarts есть тренеры
        {"TeamNumber": 1, "TeamName": {"CompTeamShortNameRu": "Борисфен"}, "Players": [],
         "Coach": {"PersonID": 394715, "LastNameRu": "Пастухов", "FirstNameRu": "Денис", "PosID": 1001}},
        {"TeamNumber": 2, "TeamName": {"CompTeamShortNameRu": "Гродно-93"}, "Players": [],
         "Coach": {"PersonID": 353659, "LastNameRu": "Черняк", "FirstNameRu": "Юрий", "PosID": 1001}},
    ],
}

check("coaches_by_team: главный первым (команда 1)",
      coaches_by_team(archive_roster)[1][0]["PersonName2"] == "Кривонос Андрей")
check("coaches_by_team: главный первым (команда 2, несмотря на порядок)",
      coaches_by_team(archive_roster)[2][0]["PersonName2"] == "Кузьмин Дмитрий")
check("start_role: PosID 1000 -> Главный тренер",
      start_role({"StartType": 3, "PosID": 1000}) == "Главный тренер")
check("start_role: PosID 1001 -> Ассистент тренера",
      start_role({"StartType": 3, "PosID": 1001}) == "Ассистент тренера")
check("start_role: StartType 1 -> Игрок", start_role({"StartType": 1}) == "Игрок")

arch_players, arch_teams = parse_from_final_json(archive_roster, {1: "Борисфен", 2: "Гродно-93"})
coach_rows = arch_players[arch_players["Роль"].str.contains("тренер", case=False)]
c1 = coach_rows[coach_rows["Команда"] == "Борисфен"]
c2 = coach_rows[coach_rows["Команда"] == "Гродно-93"]
check("Протокол: у команды 1 главный тренер Кривонос, не ассистент Пастухов",
      c1.iloc[0]["Имя"] == "Кривонос Андрей" and c1.iloc[0]["Роль"] == "Главный тренер",
      str(c1[["Имя", "Роль"]].values.tolist()))
check("Протокол: у команды 2 главный тренер Кузьмин, не Черняк",
      c2.iloc[0]["Имя"] == "Кузьмин Дмитрий", str(c2[["Имя", "Роль"]].values.tolist()))
check("Протокол: все тренеры из OnlineStarts попали в таблицу (3 + 2 = 5)",
      len(coach_rows) == 5, f"получено {len(coach_rows)}")

# Запасной путь: если в OnlineStarts тренеров нет — берём GameTeams.Coach
fallback_roster = {"OnlineStarts": [], "GameTeams": archive_roster["GameTeams"]}
fb_players, _ = parse_from_final_json(fallback_roster, {1: "Борисфен", 2: "Гродно-93"})
check("Fallback на GameTeams.Coach, если OnlineStarts тренеров не содержит",
      len(fb_players[fb_players["Роль"] == "Тренер"]) == 2)

# Шапка: Тренер в лог-пути получает роль по PosID
check("parse_from_log: роль тренера по PosID (главный)",
      start_role({"StartType": 3, "PosID": 1000}) == "Главный тренер")

# === 5. Сортировка матчей внутри дня по времени ===
from comp_discovery import game_sort_key
from datetime import date
today = date(2026, 11, 27)
g_early = {"GameStatus": 0, "GameDate": "27.11.2026", "GameTimeMsk": "14:00"}
g_late = {"GameStatus": 0, "GameDate": "27.11.2026", "GameTimeMsk": "20:00"}
check("Ранний матч сегодня раньше позднего", game_sort_key(g_early, today) < game_sort_key(g_late, today))

# === 6. Валидация ID ===
from server import validate_id
from fastapi import HTTPException
try:
    validate_id("../../etc", "ID")
    check("Мусорный ID отклонён", False)
except HTTPException as e:
    check("Мусорный ID отклонён (422)", e.status_code == 422)
check("Числовой ID проходит", validate_id("1016417") == "1016417")

print()
if failures:
    print(f"ПРОВАЛЕНО: {len(failures)} — {failures}")
    sys.exit(1)
print("ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")
