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
from api_client import match_head_coach, start_role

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

check("match_head_coach: команда 1 -> Кривонос (PosID 1000)",
      match_head_coach(archive_roster, 1)["PersonName2"] == "Кривонос Андрей")
check("match_head_coach: команда 2 -> Кузьмин, даже если стоит не первым",
      match_head_coach(archive_roster, 2)["PersonName2"] == "Кузьмин Дмитрий")
check("start_role: PosID 1000 -> Тренер (как на протоколе сайта)",
      start_role({"StartType": 3, "PosID": 1000}) == "Тренер")
check("start_role: PosID 1001 -> Ассистент тренера",
      start_role({"StartType": 3, "PosID": 1001}) == "Ассистент тренера")
check("start_role: StartType 1 -> Игрок", start_role({"StartType": 1}) == "Игрок")

arch_players, arch_teams = parse_from_final_json(archive_roster, {1: "Борисфен", 2: "Гродно-93"})
coach_rows = arch_players[arch_players["Роль"] != "Игрок"]
check("Протокол: ровно один тренер на команду (ассистенты не выводятся)",
      len(coach_rows) == 2, str(coach_rows[["Команда", "Имя", "Роль"]].values.tolist()))
c1 = coach_rows[coach_rows["Команда"] == "Борисфен"]
c2 = coach_rows[coach_rows["Команда"] == "Гродно-93"]
check("Протокол: команда 1 — Кривонос, не ассистент Пастухов (и не сезонный Пастухов из GameTeams)",
      len(c1) == 1 and c1.iloc[0]["Имя"] == "Кривонос Андрей" and c1.iloc[0]["Роль"] == "Тренер",
      str(c1[["Имя", "Роль"]].values.tolist()))
check("Протокол: команда 2 — Кузьмин, не Черняк",
      len(c2) == 1 and c2.iloc[0]["Имя"] == "Кузьмин Дмитрий", str(c2[["Имя", "Роль"]].values.tolist()))

# Нет главного тренера в протоколе -> строки тренера нет (как на сайте), GameTeams.Coach не подставляется
no_head = {
    "OnlineStarts": [s for s in archive_roster["OnlineStarts"] if not (s["TeamNumber"] == 2 and s["PosID"] == 1000)],
    "GameTeams": archive_roster["GameTeams"],
}
nh_players, _ = parse_from_final_json(no_head, {1: "Борисфен", 2: "Гродно-93"})
check("Нет PosID 1000 у команды 2 -> тренера в протоколе нет, Черняк из GameTeams не подставлен",
      len(nh_players[(nh_players["Команда"] == "Гродно-93") & (nh_players["Роль"] != "Игрок")]) == 0)

# === 4c. Полнота протокола и TTL кэша ===
from api_client import protocol_status, online_ttl, TTL_FINISHED, TTL_INCOMPLETE, TTL_LIVE, fetch_online_state
import api_client as _ac

def _roster_entries(tn, n_players, head=True):
    out = [{"StartType": 1, "TeamNumber": tn, "StartID": 100 * tn + i} for i in range(n_players)]
    if head:
        out.append({"StartType": 3, "TeamNumber": tn, "PosID": 1000, "StartID": 900 + tn})
    return out

full = {"GameStatus": 1, "OnlineStarts": _roster_entries(1, 12) + _roster_entries(2, 11)}
half = {"GameStatus": 1, "OnlineStarts": _roster_entries(1, 12, head=False) + _roster_entries(2, 2)}
live = {"GameStatus": 2, "OnlineStarts": _roster_entries(1, 12) + _roster_entries(2, 11)}

check("protocol_status: полный протокол — complete", protocol_status(full)["complete"])
check("protocol_status: без главного тренера / мало игроков — не complete",
      not protocol_status(half)["complete"])
check("TTL: завершённый полный протокол — сутки", online_ttl(full) == TTL_FINISHED)
check("TTL: завершённый неполный протокол — короткий (60 с)", online_ttl(half) == TTL_INCOMPLETE)
check("TTL: LIVE — 20 с", online_ttl(live) == TTL_LIVE)

class _FakeResp:
    def __init__(self, body, status=200):
        self._body = body
        self.status_code = status
    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("http")
    def json(self):
        return self._body

_orig_get = _ac._session.get
_ac._session.get = lambda *a, **k: _FakeResp("BadRequest")
try:
    st, dat = fetch_online_state("999000001", force_refresh=True)
    check("Протокол не выгружен (BadRequest) -> state not_uploaded, без кэша",
          st == "not_uploaded" and dat is None)
    st2, _ = fetch_online_state("999000001")
    check("Повторный вызов снова ходит в API (не закэшировано)", st2 == "not_uploaded")
finally:
    _ac._session.get = _orig_get

# === 4d. parse_from_log: ассистент не попадает в таблицу протокола ===
log_roster = {"GameStatus": 1, "OnlineStarts": [
    {"StartID": 1, "StartType": 1, "TeamNumber": 1, "PosID": 0, "PersonName2": "Игрок1", "DisplayNumber": "1"},
    {"StartID": 50, "StartType": 3, "TeamNumber": 1, "PosID": 1000, "PersonName2": "Главный", "DisplayNumber": "1"},
    {"StartID": 51, "StartType": 3, "TeamNumber": 1, "PosID": 1001, "PersonName2": "Ассистент", "DisplayNumber": "2"},
]}
lp, _ = parse_from_log([], log_roster, {1: "T1", 2: "T2"})
check("parse_from_log: тренер Главный в таблице", (lp["Имя"] == "Главный").any())
check("parse_from_log: ассистент не выводится в таблицу протокола", not (lp["Имя"] == "Ассистент").any())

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
