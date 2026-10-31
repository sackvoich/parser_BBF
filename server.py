import os
import io
import requests
import pandas as pd
from datetime import datetime, date
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, Query, HTTPException, Response
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.requests import Request
from fastapi.middleware.cors import CORSMiddleware

# Импорт существующих парсеров
from stats_parser import run_stats_calculation
from match_parser import ultimate_match_parser, get_match_summary
from match_finder import find_recent_matches
from game_tracker import build_game_charts, extract_events, process_score_events, fetch_game_data
from foul_parser import parse_fouls, save_fouls_to_csv
from team_parser import parse_team, save_team_to_csv, get_team_seasons
from pbp_parser import parse_play_by_play, build_summary_df, save_summary_to_csv, save_pbp_to_csv
from comp_discovery import discover_active_comps, refresh_comp_games, has_live_games

app = FastAPI(
    title="BBF Basketball Analytics Hub",
    description="Парсер и интерактивный аналитический портал белорусского баскетбола (БФБ)",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Монтирование статики и шаблонов
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")
os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(TEMPLATES_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://belarus.russiabasket.ru/'
}

# Кэш для активных турниров (в памяти)
_active_comps_cache: Dict[str, Any] = {
    "data": None,
    "window": None,
    "last_refresh": None
}


@app.get("/", response_class=HTMLResponse)
async def index_page(request: Request):
    """Главная страница аналитического портала."""
    return templates.TemplateResponse(request=request, name="index.html")


# ==========================================
# API: АКТИВНЫЕ ТУРНИРЫ (ГЛАВНАЯ)
# ==========================================
@app.get("/api/comps/active")
async def get_active_comps(
    days_back: int = Query(7, ge=1, le=30),
    days_forward: int = Query(7, ge=1, le=30),
    force_refresh: bool = Query(False)
):
    """Возвращает список активных турниров и их ближайшие матчи."""
    cache_key = f"{days_back}_{days_forward}"
    if not force_refresh and _active_comps_cache["data"] and _active_comps_cache["window"] == cache_key:
        return {
            "status": "cached",
            "last_refresh": _active_comps_cache["last_refresh"],
            "competitions": _active_comps_cache["data"]
        }

    try:
        comps = discover_active_comps(days_back=days_back, days_forward=days_forward, verbose=False)
        _active_comps_cache["data"] = comps
        _active_comps_cache["window"] = cache_key
        _active_comps_cache["last_refresh"] = datetime.now().isoformat()
        return {
            "status": "success",
            "last_refresh": _active_comps_cache["last_refresh"],
            "competitions": comps
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка обнаружения турниров: {str(e)}")


@app.get("/api/comps/refresh-live")
async def refresh_live_comps(
    days_back: int = Query(7, ge=1, le=30),
    days_forward: int = Query(7, ge=1, le=30)
):
    """Быстрое точечное обновление результатов/счетов без перестройки дерева."""
    comps = _active_comps_cache.get("data")
    if not comps:
        comps = discover_active_comps(days_back=days_back, days_forward=days_forward, verbose=False)
        _active_comps_cache["data"] = comps
        _active_comps_cache["window"] = f"{days_back}_{days_forward}"
    else:
        for comp in comps:
            try:
                refresh_comp_games(comp, days_back=days_back, days_forward=days_forward)
            except Exception:
                pass

    _active_comps_cache["last_refresh"] = datetime.now().isoformat()
    return {
        "status": "updated",
        "last_refresh": _active_comps_cache["last_refresh"],
        "competitions": comps
    }


# ==========================================
# API: КАЛЕНДАРЬ
# ==========================================
@app.get("/api/calendar")
async def get_calendar(
    comp_id: str = Query(..., description="ID турнира или этапа"),
    days_back: int = Query(14, ge=1, le=90),
    days_forward: int = Query(14, ge=0, le=90)
):
    """Получает расписание и результаты матчей турнира."""
    url = f"https://org.infobasket.su/Comp/GetCalendarCarousel/?comps={comp_id}&from=today-{days_back}&to=today+{days_forward}&format=json&lang=ru"
    try:
        res = requests.get(url, headers=HEADERS, timeout=20)
        res.raise_for_status()
        games = res.json()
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка календаря: {str(e)}")


# ==========================================
# API: МАТЧ (СВОДКА, ИГРОКИ, КОМАНДЫ, ИНФО)
# ==========================================
@app.get("/api/match/{game_id}/summary")
async def get_match_meta(game_id: str):
    """Метаданные матча (Match Header)."""
    summary = get_match_summary(game_id)
    if not summary:
        raise HTTPException(status_code=404, detail="Данные о матче не найдены")
    return summary


@app.get("/api/match/{game_id}/details")
async def get_match_full_details(game_id: str):
    """Комплексный парсинг статистики игроков и команд матча."""
    players_file = f"match_{game_id}_players.csv"
    teams_file = f"match_{game_id}_teams_total.csv"

    # Запускаем парсер, если файлов нет или для актуализации
    ultimate_match_parser(game_id)

    if not os.path.exists(players_file):
        raise HTTPException(status_code=404, detail="Не удалось распарсить матч")

    df_p = pd.read_csv(players_file, encoding='utf-8-sig')
    df_t = pd.read_csv(teams_file, encoding='utf-8-sig')

    summary = get_match_summary(game_id)

    return {
        "summary": summary,
        "players": df_p.fillna("").to_dict(orient="records"),
        "teams": df_t.fillna("").to_dict(orient="records")
    }


@app.get("/api/match/{game_id}/fouls")
async def get_match_fouls_api(game_id: str):
    """Список фолов матча с хронологией."""
    df_f = parse_fouls(game_id, verbose=False)
    if df_f is None or df_f.empty:
        return {"fouls": [], "total": 0, "personal": 0}

    save_fouls_to_csv(df_f, game_id, verbose=False)
    personal = len(df_f[df_f['Тип фола'].str.contains('Личный', na=False)])

    return {
        "fouls": df_f.fillna("").to_dict(orient="records"),
        "total": len(df_f),
        "personal": personal
    }


@app.get("/api/match/{game_id}/pbp")
async def get_match_pbp_api(game_id: str, include_markers: bool = Query(False)):
    """Полный Play-by-Play протокол матча."""
    df_pbp = parse_play_by_play(game_id, include_markers=include_markers, verbose=False)
    if df_pbp is None or df_pbp.empty:
        return {"events": [], "total": 0}

    save_pbp_to_csv(df_pbp, game_id, verbose=False)

    scored = len(df_pbp[df_pbp['Событие'].str.contains('забит', na=False)])

    return {
        "events": df_pbp.fillna("").to_dict(orient="records"),
        "total": len(df_pbp),
        "scored_count": scored
    }


@app.get("/api/match/{game_id}/charts-data")
async def get_match_charts_data(game_id: str):
    """Сырые данные для рендеринга интерактивных графиков на клиенте (Chart.js/Canvas)."""
    r_json = fetch_game_data(game_id)
    if not r_json:
        raise HTTPException(status_code=404, detail="Матч не найден")

    events_list, starts, t1_name, t2_name = extract_events(r_json, game_id)
    proc = process_score_events(events_list, starts)
    if not proc:
        raise HTTPException(status_code=400, detail="Недостаточно событий со счетом")

    return {
        "team1": t1_name,
        "team2": t2_name,
        "time_points": proc["time_points"],
        "score_a": proc["score_a"],
        "score_b": proc["score_b"],
        "lead_margin": proc["lead_margin"]
    }


# ==========================================
# API: СКАЧИВАНИЕ CSV ДЛЯ МАТЧА
# ==========================================
@app.get("/api/match/{game_id}/download/{file_type}")
async def download_match_csv(game_id: str, file_type: str):
    """Скачивание CSV-файлов матча: players, teams, fouls, pbp, info."""
    file_map = {
        "players": f"match_{game_id}_players.csv",
        "teams": f"match_{game_id}_teams_total.csv",
        "fouls": f"match_{game_id}_fouls.csv",
        "pbp": f"match_{game_id}_pbp.csv",
        "info": f"match_{game_id}_info.csv",
    }

    if file_type not in file_map:
        raise HTTPException(status_code=400, detail="Недопустимый тип файла")

    file_name = file_map[file_type]

    # Генерация на лету, если файла нет
    if not os.path.exists(file_name):
        if file_type in ("players", "teams"):
            ultimate_match_parser(game_id)
        elif file_type == "fouls":
            df = parse_fouls(game_id, verbose=False)
            if df is not None:
                save_fouls_to_csv(df, game_id, verbose=False)
        elif file_type == "pbp":
            df = parse_play_by_play(game_id, verbose=False)
            if df is not None:
                save_pbp_to_csv(df, game_id, verbose=False)
        elif file_type == "info":
            df = build_summary_df(game_id)
            if df is not None:
                save_summary_to_csv(df, game_id, verbose=False)

    if not os.path.exists(file_name):
        raise HTTPException(status_code=404, detail="Файл не удалось сгенерировать")

    return FileResponse(
        path=file_name,
        filename=file_name,
        media_type="text/csv"
    )


# ==========================================
# API: КОМАНДЫ
# ==========================================
@app.get("/api/team/{team_id}/seasons")
async def get_team_seasons_api(team_id: str):
    """Список сезонов команды."""
    seasons = get_team_seasons(team_id)
    if not seasons:
        raise HTTPException(status_code=404, detail="Сезоны не найдены")
    return {"seasons": seasons}


@app.get("/api/team/{team_id}/parse")
async def parse_team_api(
    team_id: str,
    season_id: Optional[int] = Query(None),
    min_games: int = Query(5, ge=0, le=30)
):
    """Парсинг состава, тренеров и статистики команды (с прошлым сезоном)."""
    res = parse_team(team_id, season_id=season_id, min_games=min_games, verbose=False)
    if not res:
        raise HTTPException(status_code=404, detail="Не удалось распарсить команду")

    # Сохраняем CSV для экспорта
    save_team_to_csv(res, verbose=False)

    return {
        "team_id": res["team_id"],
        "team_name": res["team_name"],
        "season_name": res["season_name"],
        "comp_name": res["comp_name"],
        "prev_season_name": res["prev_season_name"],
        "prev_comp_name": res["prev_comp_name"],
        "has_previous": res["previous"] is not None,
        "roster": res["roster_df"].fillna("").to_dict(orient="records") if res.get("roster_df") is not None else [],
        "coaches": res["coaches_df"].fillna("").to_dict(orient="records") if res.get("coaches_df") is not None else [],
        "stats": res["stats_df"].fillna("").to_dict(orient="records") if res.get("stats_df") is not None else [],
        "stats_prev": res["stats_prev_df"].fillna("").to_dict(orient="records") if res.get("stats_prev_df") is not None else [],
        "counts": {
            "players": len(res["roster_df"]) if res.get("roster_df") is not None else 0,
            "coaches": len(res["coaches_df"]) if res.get("coaches_df") is not None else 0,
            "games": (res["current"]["stats"].get("GameCount") or 0) if res.get("current") else 0
        }
    }


@app.get("/api/team/{team_id}/download/{file_type}")
async def download_team_csv(team_id: str, file_type: str):
    """Скачивание файлов команды: roster, coaches, stats."""
    # Ищем существующие файлы
    if file_type == "roster":
        filename = f"team_{team_id}_roster.csv"
    elif file_type == "coaches":
        filename = f"team_{team_id}_coaches.csv"
    elif file_type == "stats":
        # ищем первый попавшийся файл stats для команды
        files = [f for f in os.listdir(".") if f.startswith(f"team_{team_id}_stats_")]
        filename = files[0] if files else None
    else:
        filename = None

    if not filename or not os.path.exists(filename):
        # генерируем
        res = parse_team(team_id, verbose=False)
        if res:
            save_team_to_csv(res, verbose=False)

    if filename and os.path.exists(filename):
        return FileResponse(path=filename, filename=filename, media_type="text/csv")
    raise HTTPException(status_code=404, detail="Файл не найден")


# ==========================================
# API: ТУРНИР (ТАБЛИЦА + ШАХМАТКА)
# ==========================================
@app.get("/api/tournament/stages")
async def get_tournament_stages(root_id: str):
    """Поиск этапов турнира по ID сезона."""
    url = f"https://org.infobasket.su/Widget/CompIssue/{root_id}?format=json&lang=ru"
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        data = r.json()
        stages = data.get('Comps', []) or data.get('Children', [])
        if not stages:
            p_comp = data.get('ParentComp', {})
            return [{"id": root_id, "name": p_comp.get('CompShortNameRu') or 'Основной этап'}]
        return [{"id": s['CompID'], "name": s.get('CompShortNameRu') or s.get('CompNameRu')} for s in stages]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка этапов: {str(e)}")


@app.get("/api/tournament/calculate")
async def calculate_tournament_stats(comp_id: str, stage_name: str = "tournament"):
    """Рассчитывает Standings и Шахматку результатов."""
    success = run_stats_calculation(comp_id, stage_name)
    if not success:
        raise HTTPException(status_code=400, detail="Не удалось рассчитать таблицу турнира")

    safe_name = stage_name.replace(" ", "_").replace("/", "-")
    s_file = f"standings_{comp_id}_{safe_name}.csv"
    c_file = f"crosstable_{comp_id}_{safe_name}.csv"

    standings = []
    crosstable = {}

    if os.path.exists(s_file):
        df_s = pd.read_csv(s_file, encoding='utf-8-sig')
        standings = df_s.fillna("").to_dict(orient="records")

    if os.path.exists(c_file):
        df_c = pd.read_csv(c_file, encoding='utf-8-sig', index_col=0)
        crosstable = {
            "teams": list(df_c.columns),
            "rows": [
                {"team": idx, "scores": [str(v) if pd.notna(v) else "" for v in row.values]}
                for idx, row in df_c.iterrows()
            ]
        }

    return {
        "status": "success",
        "comp_id": comp_id,
        "stage_name": stage_name,
        "standings_file": s_file,
        "crosstable_file": c_file,
        "standings": standings,
        "crosstable": crosstable
    }


@app.get("/api/tournament/download/{comp_id}/{safe_name}/{kind}")
async def download_tournament_csv(comp_id: str, safe_name: str, kind: str):
    """Скачивание standings или crosstable."""
    file_map = {
        "standings": f"standings_{comp_id}_{safe_name}.csv",
        "crosstable": f"crosstable_{comp_id}_{safe_name}.csv"
    }
    filename = file_map.get(kind)
    if not filename or not os.path.exists(filename):
        raise HTTPException(status_code=404, detail="Файл не найден")
    return FileResponse(path=filename, filename=filename, media_type="text/csv")


# Точка входа для локального запуска
if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=True)
