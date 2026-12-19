"""
BBF Basketball Analytics Hub — FastAPI бэкенд.

Принципы:
- Роуты — обычные def (FastAPI выполняет их в пуле потоков, event loop не блокируется)
- Все данные матча отдаются одним бандлом /api/match/{id}/full (1 запрос к ИнфоБаскету)
- CSV генерируются в памяти (io.StringIO + Response) — ноль файлов на диске, ноль гонок
- Кэш активных турниров: per-window ключ + TTL + Lock
- Валидация всех ID: только цифры
"""
import io
import re
import time
import threading
from datetime import datetime
from typing import Optional

import pandas as pd
from fastapi import FastAPI, Query, HTTPException, Path
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.requests import Request
from fastapi.middleware.cors import CORSMiddleware
import os

from api_client import get_online, get_json, invalidate_game, fetch_online_state
from match_parser import get_match_summary, compute_match_tables
from foul_parser import parse_fouls
from pbp_parser import parse_play_by_play, build_summary_df
from team_parser import parse_team, get_team_seasons
from stats_parser import compute_standings, safe_filename
from comp_discovery import discover_active_comps, refresh_comp_games, has_live_games
from game_math import fetch_game_data, extract_events, process_score_events

app = FastAPI(
    title="BBF Basketball Analytics Hub",
    description="Парсер и аналитический портал белорусского баскетбола (БФБ)",
    version="2.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")
os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(TEMPLATES_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

# === Валидация ID (только цифры, защита от path traversal и мусора) ===
ID_PATTERN = re.compile(r'^\d{1,12}$')


def validate_id(value: str, label: str = "ID") -> str:
    if not ID_PATTERN.match(str(value)):
        raise HTTPException(status_code=422, detail=f"{label} должен быть числом (получено: {value!r})")
    return str(value)


# === Кэш активных турниров: ключ = окно дат, TTL, Lock ===
COMPS_CACHE_TTL = 90  # секунд
_comps_cache = {}     # (days_back, days_forward) -> {"data": [...], "ts": monotonic}
_comps_lock = threading.Lock()


def _comps_cache_get(window):
    with _comps_lock:
        entry = _comps_cache.get(window)
        if entry and time.monotonic() - entry["ts"] < COMPS_CACHE_TTL:
            # Возвращаем глубокую копию списка записей, чтобы refresh не мутировал кэш
            return [dict(c) for c in entry["data"]]
    return None


def _comps_cache_set(window, data):
    with _comps_lock:
        _comps_cache[window] = {"data": data, "ts": time.monotonic()}


def _df_records(df):
    """DataFrame -> list[dict] с заполнением пустых значений."""
    if df is None or df.empty:
        return []
    return df.fillna("").to_dict(orient="records")


_TRANSLIT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e',
    'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'h', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
}


def _translit(text: str) -> str:
    """Кириллица -> латиница (для ASCII-fallback имени файла)."""
    out = []
    for ch in text:
        low = ch.lower()
        if low in _TRANSLIT:
            tr = _TRANSLIT[low]
            out.append(tr.capitalize() if ch.isupper() and tr else tr)
        else:
            out.append(ch)
    return ''.join(out)


def _content_disposition(filename: str) -> str:
    """
    Content-Disposition по RFC 5987: HTTP-заголовки кодируются latin-1,
    кириллица в filename роняет Response с UnicodeEncodeError (500).
    Отдаём транслитерированный ASCII-fallback + filename*=UTF-8''<percent-encoded>
    (браузеры возьмут полное имя из filename*).
    """
    from urllib.parse import quote
    ascii_fallback = _translit(filename).encode('ascii', 'ignore').decode('ascii') or 'download.csv'
    encoded = quote(filename, safe='')
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded}"


def _csv_response(df: pd.DataFrame, filename: str, index: bool = False) -> Response:
    """CSV в памяти (utf-8-sig для Excel) — без записи на диск."""
    buf = io.StringIO()
    df.to_csv(buf, index=index)
    return Response(
        content=buf.getvalue().encode('utf-8-sig'),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": _content_disposition(filename)}
    )


@app.get("/", response_class=HTMLResponse)
def index_page(request: Request):
    """Главная страница портала."""
    return templates.TemplateResponse(request=request, name="index.html")


# ==========================================
# API: АКТИВНЫЕ ТУРНИРЫ
# ==========================================
@app.get("/api/comps/active")
def get_active_comps(
    days_back: int = Query(7, ge=1, le=30),
    days_forward: int = Query(7, ge=1, le=30),
    force_refresh: bool = Query(False)
):
    """Список активных турниров и их матчи (кэш per-window с TTL)."""
    window = (days_back, days_forward)
    if not force_refresh:
        cached = _comps_cache_get(window)
        if cached is not None:
            return {"status": "cached", "competitions": cached}

    try:
        comps = discover_active_comps(days_back=days_back, days_forward=days_forward, verbose=False)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Ошибка обнаружения турниров: {e}")

    _comps_cache_set(window, comps)
    return {
        "status": "success",
        "last_refresh": datetime.now().isoformat(),
        "competitions": comps,
    }


@app.get("/api/comps/refresh-live")
def refresh_live_comps(
    days_back: int = Query(7, ge=1, le=30),
    days_forward: int = Query(7, ge=1, le=30)
):
    """
    Быстрое точечное обновление матчей. Работает со СВОЕЙ копией кэша
    для конкретного окна — чужие окна не перетираются.
    """
    window = (days_back, days_forward)
    comps = _comps_cache_get(window)
    if comps is None:
        comps = discover_active_comps(days_back=days_back, days_forward=days_forward, verbose=False)
    else:
        for comp in comps:
            try:
                refresh_comp_games(comp, days_back=days_back, days_forward=days_forward)
            except Exception:
                pass

    _comps_cache_set(window, comps)
    return {
        "status": "updated",
        "last_refresh": datetime.now().isoformat(),
        "competitions": comps,
    }


# ==========================================
# API: КАЛЕНДАРЬ
# ==========================================
@app.get("/api/calendar")
def get_calendar(
    comp_id: str = Query(...),
    days_back: int = Query(14, ge=1, le=90),
    days_forward: int = Query(14, ge=0, le=90)
):
    """Расписание и результаты матчей турнира."""
    validate_id(comp_id, "ID турнира")
    games = get_json(
        "Comp/GetCalendarCarousel/",
        {'comps': comp_id, 'from': f'today-{days_back}', 'to': f'today+{days_forward}', 'format': 'json', 'lang': 'ru'}
    )
    if not isinstance(games, list):
        return {"matches": []}

    matches = []
    for g in games:
        game_status = g.get('GameStatus', 0)
        if game_status == 1:
            status_str = "ЗАВЕРШЕН"
            score = f"{g.get('ScoreA', 0)}:{g.get('ScoreB', 0)}"
        elif game_status == 2:
            status_str = "LIVE"
            score = f"{g.get('ScoreA', 0)}:{g.get('ScoreB', 0)}"
        else:
            status_str = "ЗАПЛАНИРОВАН"
            score = g.get('GameTimeMsk') or g.get('GameTime') or "--:--"

        matches.append({
            "id": g.get("GameID"),
            "date": g.get("GameDate"),
            "day": g.get("DayOfWeekRu") or "",
            "time": g.get("GameTimeMsk") or g.get("GameTime") or "",
            "team_a": (g.get("ShortTeamNameAru") or g.get("TeamNameAru") or "").strip(),
            "team_b": (g.get("ShortTeamNameBru") or g.get("TeamNameBru") or "").strip(),
            "score": score,
            "status": status_str,
            "status_code": game_status,
            "tournament": g.get("CompNameRu") or ""
        })
    return {"matches": matches}


# ==========================================
# API: МАТЧ — ЕДИНЫЙ БАНДЛ
# ==========================================
NOT_UPLOADED_DETAIL = (
    "Протокол матча ещё не выгружен федерацией. Обычно он появляется "
    "через некоторое время после окончания игры — попробуйте позже."
)


def _require_online(game_id: str, force_refresh: bool = False) -> dict:
    """
    GetOnline для матча или понятная HTTP-ошибка:
      425 — протокол ещё не выгружен (клиент покажет «Повторить»);
      502 — сеть / API недоступны.
    """
    state, data = fetch_online_state(game_id, force_refresh=force_refresh)
    if state == 'not_uploaded':
        raise HTTPException(status_code=425, detail=NOT_UPLOADED_DETAIL)
    if state == 'error' or not data:
        raise HTTPException(status_code=502, detail="Не удалось получить данные матча (сеть или API недоступны).")
    return data


def _build_match_bundle(game_id: str, include_markers: bool = False, force_refresh: bool = False):
    """
    Собирает ВСЁ по матчу из ОДНОГО загруженного GetOnline JSON:
    summary, players, teams, fouls, pbp, charts.
    """
    if force_refresh:
        invalidate_game(game_id)
    data = _require_online(game_id)

    summary = get_match_summary(game_id, data=data)
    player_df, team_df = compute_match_tables(game_id, roster_data=data)
    fouls_df = parse_fouls(game_id, verbose=False, data=data)
    pbp_df = parse_play_by_play(game_id, include_markers=include_markers, verbose=False, data=data)

    # Графики: события из того же JSON (лог догрузится из кэша при необходимости)
    charts = None
    try:
        events_list, starts, t1, t2 = extract_events(data, game_id)
        proc = process_score_events(events_list, starts)
        if proc:
            charts = {"team1": t1, "team2": t2, **proc}
    except Exception:
        charts = None

    personal_fouls = 0
    if fouls_df is not None and not fouls_df.empty:
        personal_fouls = int(fouls_df['Тип фола'].str.contains('Личный', na=False).sum())

    scored_count = 0
    if pbp_df is not None and not pbp_df.empty:
        scored_count = int(pbp_df['Событие'].str.contains('забит', na=False).sum())

    return {
        "game_id": game_id,
        "summary": summary,
        "players": _df_records(player_df),
        "teams": _df_records(team_df),
        "fouls": {
            "rows": _df_records(fouls_df),
            "total": len(fouls_df) if fouls_df is not None else 0,
            "personal": personal_fouls,
        },
        "pbp": {
            "rows": _df_records(pbp_df),
            "total": len(pbp_df) if pbp_df is not None else 0,
            "scored_count": scored_count,
        },
        "charts": charts,
    }


@app.get("/api/match/{game_id}/full")
def get_match_full(
    game_id: str = Path(...),
    include_markers: bool = Query(False),
    force_refresh: bool = Query(False)
):
    """Единый бандл: вся информация о матче одним запросом."""
    validate_id(game_id, "ID матча")
    return _build_match_bundle(game_id, include_markers=include_markers, force_refresh=force_refresh)


@app.get("/api/match/{game_id}/summary")
def get_match_meta(game_id: str = Path(...)):
    """Метаданные матча (Match Header)."""
    validate_id(game_id, "ID матча")
    summary = get_match_summary(game_id)
    if not summary:
        raise HTTPException(status_code=404, detail="Данные о матче не найдены")
    return summary


# ==========================================
# API: СКАЧИВАНИЕ CSV (в памяти, всегда свежие данные)
# ==========================================
@app.get("/api/match/{game_id}/download/{file_type}")
def download_match_csv(game_id: str = Path(...), file_type: str = Path(...)):
    """CSV матча: players, teams, fouls, pbp, info. Генерируется в памяти."""
    validate_id(game_id, "ID матча")
    allowed = {"players", "teams", "fouls", "pbp", "info"}
    if file_type not in allowed:
        raise HTTPException(status_code=400, detail="Недопустимый тип файла")

    data = _require_online(game_id)

    if file_type in ("players", "teams"):
        player_df, team_df = compute_match_tables(game_id, roster_data=data)
        df = player_df if file_type == "players" else team_df
        suffix = "players" if file_type == "players" else "teams_total"
    elif file_type == "fouls":
        df = parse_fouls(game_id, verbose=False, data=data)
        suffix = "fouls"
    elif file_type == "pbp":
        df = parse_play_by_play(game_id, verbose=False, data=data)
        suffix = "pbp"
    else:  # info
        df = build_summary_df(game_id, summary=get_match_summary(game_id, data=data))
        suffix = "info"

    if df is None or df.empty:
        raise HTTPException(status_code=404, detail="Данных для файла нет")

    return _csv_response(df, f"match_{game_id}_{suffix}.csv")


# ==========================================
# API: КОМАНДЫ
# ==========================================
@app.get("/api/team/{team_id}/seasons")
def get_team_seasons_api(team_id: str = Path(...)):
    """Список сезонов команды."""
    validate_id(team_id, "ID команды")
    seasons = get_team_seasons(team_id)
    if not seasons:
        raise HTTPException(status_code=404, detail="Сезоны не найдены. Проверьте ID команды.")
    return {"seasons": seasons}


def _team_payload(res):
    return {
        "team_id": res["team_id"],
        "team_name": res["team_name"],
        "season_name": res["season_name"],
        "comp_name": res["comp_name"],
        "comp_id": res["current"]["comp"]["CompID"] if res.get("current") else None,
        "prev_season_name": res["prev_season_name"],
        "prev_comp_name": res["prev_comp_name"],
        "prev_comp_id": res["previous"]["comp"]["CompID"] if res.get("previous") else None,
        "has_previous": res["previous"] is not None,
        "roster": _df_records(res.get("roster_df")),
        "coaches": _df_records(res.get("coaches_df")),
        "stats": _df_records(res.get("stats_df")),
        "stats_prev": _df_records(res.get("stats_prev_df")),
        "counts": {
            "players": len(res["roster_df"]) if res.get("roster_df") is not None else 0,
            "coaches": len(res["coaches_df"]) if res.get("coaches_df") is not None else 0,
            "games": (res["current"]["stats"].get("GameCount") or 0) if res.get("current") else 0,
        },
    }


@app.get("/api/team/{team_id}/parse")
def parse_team_api(
    team_id: str = Path(...),
    season_id: Optional[int] = Query(None),
    min_games: int = Query(5, ge=0, le=30)
):
    """Парсинг состава, тренеров и статистики команды (с прошлым сезоном)."""
    validate_id(team_id, "ID команды")
    res = parse_team(team_id, season_id=season_id, min_games=min_games, verbose=False)
    if not res:
        raise HTTPException(status_code=404, detail="Не удалось распарсить команду. Проверьте ID.")
    return _team_payload(res)


@app.get("/api/team/{team_id}/download/{file_type}")
def download_team_csv(
    team_id: str = Path(...),
    file_type: str = Path(...),
    season_id: Optional[int] = Query(None),
    prev: bool = Query(False)
):
    """
    CSV команды в памяти: roster, coaches, stats (текущий или прошлый сезон).
    Никаких файлов на диске — баг с 404 и рандомным сезоном исключён.
    """
    validate_id(team_id, "ID команды")
    allowed = {"roster", "coaches", "stats"}
    if file_type not in allowed:
        raise HTTPException(status_code=400, detail="Недопустимый тип файла")

    res = parse_team(team_id, season_id=season_id, verbose=False)
    if not res:
        raise HTTPException(status_code=404, detail="Команда не найдена")

    if file_type == "roster":
        df = res.get("roster_df")
        filename = f"team_{team_id}_roster.csv"
    elif file_type == "coaches":
        df = res.get("coaches_df")
        filename = f"team_{team_id}_coaches.csv"
    else:
        if prev:
            df = res.get("stats_prev_df")
            comp_id = res["previous"]["comp"]["CompID"] if res.get("previous") else None
            if df is None or comp_id is None:
                raise HTTPException(status_code=404, detail="Статистики прошлого сезона нет")
        else:
            df = res.get("stats_df")
            comp_id = res["current"]["comp"]["CompID"] if res.get("current") else None
            if comp_id is None:
                raise HTTPException(status_code=404, detail="Статистики нет")
        filename = f"team_{team_id}_stats_{comp_id}.csv"

    if df is None or df.empty:
        raise HTTPException(status_code=404, detail="Данных для файла нет")

    return _csv_response(df, filename)


# ==========================================
# API: ТУРНИР
# ==========================================
@app.get("/api/tournament/stages")
def get_tournament_stages(root_id: str = Query(...)):
    """Поиск этапов турнира по ID сезона."""
    validate_id(root_id, "ID сезона")
    data = get_json(f"Widget/CompIssue/{root_id}", {'format': 'json', 'lang': 'ru'})
    if not data:
        raise HTTPException(status_code=404, detail="Сезон не найден")
    stages = data.get('Comps', []) or data.get('Children', [])
    if not stages:
        p_comp = data.get('ParentComp', {}) or {}
        return [{"id": root_id, "name": p_comp.get('CompShortNameRu') or 'Основной этап'}]
    return [{"id": s['CompID'], "name": s.get('CompShortNameRu') or s.get('CompNameRu')} for s in stages]


@app.get("/api/tournament/calculate")
def calculate_tournament_stats(comp_id: str = Query(...)):
    """
    Standings + шахматка в памяти. Имя этапа берём из API (не из пользовательского
    ввода — исключаем XSS через эхо stage_name).
    """
    validate_id(comp_id, "ID этапа")

    # Реальное имя этапа из CompIssue (ParentComp)
    meta = get_json(f"Widget/CompIssue/{comp_id}", {'format': 'json', 'lang': 'ru'})
    stage_name = 'tournament'
    if meta:
        pc = meta.get('ParentComp', {}) or {}
        stage_name = pc.get('CompShortNameRu') or pc.get('CompNameRu') or 'tournament'

    df_s, matrix = compute_standings(comp_id, stage_name)
    if df_s is None:
        raise HTTPException(status_code=400, detail="Не удалось рассчитать таблицу турнира")

    crosstable = {}
    if matrix is not None and not matrix.empty:
        crosstable = {
            "teams": list(matrix.columns),
            "rows": [
                {"team": idx, "scores": [str(v) if pd.notna(v) else "" for v in row.values]}
                for idx, row in matrix.iterrows()
            ],
        }

    return {
        "status": "success",
        "comp_id": comp_id,
        "stage_name": stage_name,
        "safe_name": safe_filename(stage_name),
        "standings": _df_records(df_s),
        "crosstable": crosstable,
    }


@app.get("/api/tournament/{comp_id}/download/{kind}")
def download_tournament_csv(comp_id: str = Path(...), kind: str = Path(...)):
    """CSV турнира в памяти: standings или crosstable."""
    validate_id(comp_id, "ID этапа")
    if kind not in ("standings", "crosstable"):
        raise HTTPException(status_code=400, detail="Недопустимый тип файла")

    meta = get_json(f"Widget/CompIssue/{comp_id}", {'format': 'json', 'lang': 'ru'})
    stage_name = 'tournament'
    if meta:
        pc = meta.get('ParentComp', {}) or {}
        stage_name = pc.get('CompShortNameRu') or pc.get('CompNameRu') or 'tournament'

    df_s, matrix = compute_standings(comp_id, stage_name)
    if df_s is None:
        raise HTTPException(status_code=404, detail="Данных турнира нет")

    safe_name = safe_filename(stage_name)
    if kind == "standings":
        return _csv_response(df_s, f"standings_{comp_id}_{safe_name}.csv")

    # crosstable: индекс (названия команд) — первая колонка
    return _csv_response(matrix, f"crosstable_{comp_id}_{safe_name}.csv", index=True)


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=True)
