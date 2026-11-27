# 🏀 BBF Basketball Analytics Hub

[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com/)
[![Render Ready](https://img.shields.io/badge/Render-Deployment%20Ready-46E3B7.svg)](https://render.com/)
[![Chart.js](https://img.shields.io/badge/Chart.js-Interactive-FF6384.svg)](https://www.chartjs.org/)

Аналитический веб-портал и набор парсеров для соревнований Белорусской федерации баскетбола (БФБ).
Бэкенд — **FastAPI**, фронтенд — **Vanilla JS SPA + Chart.js**. Готов к развёртыванию на **Render**.

Данные извлекаются из системы `org.infobasket.su` (используется сайтом `belarus.russiabasket.ru`).

---

## 📋 Оглавление

- [Архитектура](#-архитектура)
- [Развёртывание на Render](#-развёртывание-на-render)
- [Локальный запуск](#-локальный-запуск)
- [Возможности портала](#-возможности-портала)
- [CLI-утилиты](#-cli-утилиты)
- [Структура проекта](#-структура-проекта)
- [REST API Endpoints](#-rest-api-endpoints)
- [Форматы CSV](#-форматы-csv)

---

## 🏗 Архитектура

- **Единый HTTP-клиент** (`api_client.py`): `requests.Session()` с keep-alive и TTL-кэшем
  `GetOnline` / `GetOnlinePlays` (LIVE — 20 сек, завершённые матчи — сутки).
- **Один бандл на матч**: `/api/match/{id}/full` отдаёт сводку, статистку, фолы, PBP и данные
  графиков из ОДНОЙ загрузки JSON — вместо 6–9 запросов к федерации.
- **CSV в памяти**: выгрузки генерируются через `io.StringIO` — ноль файлов на диске,
  ноль гонок данных, всегда свежие данные.
- **Неблокирующий сервер**: роуты — обычные `def` (FastAPI выполняет их в пуле потоков),
  календари турниров опрашиваются параллельно (`ThreadPoolExecutor`).
- **Честная математика**: сквозное время матча с корректными овертаймами (600 дс/мин всегда),
  фильтрация удалённых событий (`SysStatus == 0`), реальная стартовая пятёрка,
  зеркальный счёт в шахматке, тай-брейк по личным встречам, учёт неявок (0 очков).
- **Время Минска (UTC+3)** зафиксировано в коде — даты не «плывут» на серверах в UTC.
- **Безопасность**: валидация всех ID (`^\d+$`), экранирование HTML на клиенте,
  имя этапа берётся из API, а не из пользовательского ввода.

---

## 🚀 Развёртывание на Render

### Вариант 1: Blueprint (render.yaml)

1. Загрузите проект в GitHub / GitLab.
2. В панели [Render](https://dashboard.render.com/): **New +** → **Blueprint**.
3. Подключите репозиторий — Render обнаружит `render.yaml` и создаст Web Service:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn server:app --host 0.0.0.0 --port $PORT`
4. **Apply** — сервис будет доступен по адресу `https://your-app.onrender.com`.

### Вариант 2: Docker

**New Web Service** → среда **Docker** → Render соберёт образ из `Dockerfile`
(python:3.11-slim, без matplotlib и компиляторов — образ лёгкий, старт быстрый).

> Free Tier: 512 MB RAM, засыпание после 15 минут простоя. Серверный импорт
> matplotlib исключён — графики рисует Chart.js в браузере.

---

## 💻 Локальный запуск

```bash
git clone https://github.com/sackvoich/parser_BBF.git
cd parser_BBF

python -m venv venv
venv\Scripts\activate      # Windows
source venv/bin/activate   # Linux/macOS

pip install -r requirements.txt

uvicorn server:app --host 127.0.0.1 --port 8000 --reload
```

Откройте: `http://127.0.0.1:8000`

---

## ✨ Возможности портала

- 🏠 **Главная (Live Hub)** — автообнаружение играющихся турниров БФБ, быстрые кнопки
  перехода к матчам (🔴 LIVE / ✅ завершён / ⏳ ожидается), раскрытие ВСЕХ матчей турнира,
  кнопки «Календарь» и «Таблица» на каждой карточке, фоновое автообновление (30 сек).
- 📅 **Календарь** — матчи турнира за период, фильтр по статусу, переход к парсингу в клик.
- 🏀 **Разбор матча** — табло со счётом по четвертям, интерактивные графики
  (линейная ось времени, двухцветный Lead Tracker), статистика игроков и команд,
  PBP с фильтрами по периоду и типу события (+ служебные маркеры по галке),
  фолы с метриками, экспорт всех CSV.
- 👥 **Профиль команды** — селектор сезона, ростер, тренеры, сезонная статистика
  с автоподтягиванием прошлого сезона при нехватке игр.
- 📊 **Турнир** — этапы по ID сезона, Standings (личные встречи при равенстве очков,
  неявки = 0), шахматка с зеркальным счётом.

---

## 🖥 CLI-утилиты

CLI сохранены для оффлайн-работы (пишут CSV на диск):

```bash
python comp_discovery.py 7 7        # активные турниры БФБ
python match_parser.py 1016417      # статистика матча -> CSV
python pbp_parser.py 1016417 --all  # инфо + play-by-play -> CSV
python foul_parser.py 1016460       # фолы матча -> CSV
python team_parser.py 25724         # ростер + тренеры + статистика -> CSV
python match_finder.py 50758        # календарь турнира -> CSV
python game_tracker.py 1016417      # PNG-графики (нужен matplotlib, ставится отдельно)
```

> Старое Streamlit-приложение перенесено в `legacy/app_streamlit.py` (не используется).

---

## 📁 Структура проекта

```
parser_BBF/
├── server.py             # FastAPI бэкенд и REST API
├── api_client.py         # Единый HTTP-клиент: Session + TTL-кэш
├── game_math.py          # Математика хода матча (без matplotlib)
├── comp_discovery.py     # Обнаружение активных турниров (параллельный обход)
├── match_parser.py       # Статистика матча из лога / архивного JSON
├── pbp_parser.py         # Инфо матча + play-by-play протокол
├── foul_parser.py        # Фолы матча (обратный отсчёт, как на табло)
├── team_parser.py        # Ростер, тренеры, сезонная статистика
├── stats_parser.py       # Standings + шахматка (в памяти)
├── match_finder.py       # CLI: календарь турнира
├── game_tracker.py       # CLI: PNG-графики (matplotlib, опционально)
├── templates/index.html  # HTML портала
├── static/style.css      # Стили (адаптив, тёмная тема)
├── static/app.js         # SPA-клиент (escapeHtml, фильтры, Chart.js)
├── legacy/               # Старое Streamlit-приложение (архив)
├── requirements.txt      # Зависимости (без matplotlib/streamlit)
├── Dockerfile            # Образ для Render
├── render.yaml           # Render Blueprint
├── Procfile              # PaaS-конфигурация
└── InfoBasketWebApi.md   # Спецификация API ИнфоБаскет
```

---

## 🌐 REST API Endpoints

| Метод | Эндпоинт | Описание |
|---|---|---|
| `GET` | `/` | Главная страница портала |
| `GET` | `/api/comps/active` | Активные турниры (кэш per-window, TTL 90 сек) |
| `GET` | `/api/comps/refresh-live` | Точечное обновление счетов LIVE |
| `GET` | `/api/calendar` | Календарь матчей по ID турнира |
| `GET` | `/api/match/{id}/full` | **Бандл**: сводка + игроки + команды + фолы + PBP + графики |
| `GET` | `/api/match/{id}/summary` | Только шапка матча |
| `GET` | `/api/match/{id}/download/{type}` | CSV: `players`, `teams`, `pbp`, `fouls`, `info` |
| `GET` | `/api/team/{id}/seasons` | Сезоны команды |
| `GET` | `/api/team/{id}/parse` | Ростер + тренеры + статистика (`season_id`, `min_games`) |
| `GET` | `/api/team/{id}/download/{type}` | CSV: `roster`, `coaches`, `stats` (`prev=true` — прошлый сезон) |
| `GET` | `/api/tournament/stages` | Этапы по ID сезона |
| `GET` | `/api/tournament/calculate` | Standings + шахматка |
| `GET` | `/api/tournament/{id}/download/{kind}` | CSV: `standings`, `crosstable` |

Все ID валидируются (только цифры). Ошибки возвращаются с корректными HTTP-кодами
и полем `detail` — фронтенд показывает их вместо «undefined».

---

## 📊 Форматы CSV

Кодировка `utf-8-sig` (корректное открытие в Excel / Google Sheets):

- `match_<ID>_players.csv` — статистика игроков (минуты, броски, подборы, +/-, КПИ)
- `match_<ID>_teams_total.csv` — командная статистика
- `match_<ID>_info.csv` — паспорт матча (счёт, периоды, место, зрители, судьи)
- `match_<ID>_pbp.csv` — протокол событий (обратный отсчёт времени, текущий счёт)
- `match_<ID>_fouls.csv` — фолы (время совпадает с PBP)
- `team_<ID>_roster.csv` — заявочный лист
- `team_<ID>_coaches.csv` — тренерский штаб
- `team_<ID>_stats_<COMP_ID>.csv` — сезонная статистика
- `standings_<ID>_<этап>.csv` — турнирная таблица
- `crosstable_<ID>_<этап>.csv` — шахматка (счёт зеркалится в обратной ячейке)
