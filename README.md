# 🏀 BBF Basketball Analytics Hub

[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com/)
[![Render Ready](https://img.shields.io/badge/Render-Deployment%20Ready-46E3B7.svg)](https://render.com/)
[![Chart.js](https://img.shields.io/badge/Chart.js-Interactive-FF6384.svg)](https://www.chartjs.org/)

Современный аналитический веб-портал и набор парсеров для соревнований Белорусской федерации баскетбола (БФБ). Проект полностью переведён со Streamlit на **FastAPI + чистый Vanilla SPA фронтенд (HTML/CSS/JS + Chart.js)** для максимального быстродействия, отсутствия задержек и удобного развёртывания на **Render**.

Данные извлекаются из официальной системы org.infobasket.su (используется сайтом elarus.russiabasket.ru).

---

## 📋 Оглавление

- [✨ Что изменилось по сравнению со Streamlit](#-что-изменилось-по-сравнению-со-streamlit)
- [🚀 Развёртывание на Render](#-развёртывание-на-render)
- [💻 Локальный запуск](#-локальный-запуск)
- [✨ Возможности портала](#-возможности-портала)
- [📁 Структура проекта](#-структура-проекта)
- [🌐 REST API Endpoints](#-rest-api-endpoints)
- [📊 Форматы выходных данных и CSV](#-форматы-выходных-данных-и-csv)

---

## ✨ Что изменилось по сравнению со Streamlit

1. **Мгновенный отклик и плавный UX**: Нет постоянных перезагрузок скрипта при каждом клике. Переключение между вкладками, поиск и открытие матчей происходят без задержек.
2. **Фоновое автообновление LIVE**: Обновление счетов матчей происходит незаметно в фоновом режиме, не сбрасывая активную вкладку и положение страницы.
3. **Интерактивные графики Chart.js**: Вместо тяжеловесных статичных картинок графики прогрессии счёта и Lead Tracker теперь интерактивные (плавные анимации, точные подсказки при наведении курсора на конкретную минуту матча).
4. **Быстрый переход к матчу**: В карточках турниров отображаются кнопки со всеми матчами диапазона — клик сразу открывает детальный разбор матча.
5. **Готовность к Render**: Добавлены Dockerfile, 
ender.yaml и Procfile.

---

## 🚀 Развёртывание на Render

### Вариант 1: Через Blueprint (render.yaml) — Самый простой способ

1. Загрузите проект в ваш GitHub / GitLab репозиторий.
2. Войдите в панель [Render.com](https://dashboard.render.com/).
3. Нажмите **New +** ➡️ **Blueprint**.
4. Подключите ваш репозиторий. Render автоматически обнаружит 
ender.yaml и создаст Web Service:
   - **Environment:** Python
   - **Build Command:** pip install -r requirements.txt
   - **Start Command:** uvicorn server:app --host 0.0.0.0 --port 
5. Нажмите **Apply** — проект соберётся и станет доступен по публичному URL https://your-app.onrender.com.

### Вариант 2: Через Dockerfile

1. В Render создайте **New Web Service**.
2. Выберите тип среды **Docker**.
3. Render автоматически соберёт образ из включённого в репозиторий Dockerfile.

---

## 💻 Локальный запуск

### 1. Установка зависимостей

`ash
# Клонирование
git clone https://github.com/sackvoich/parser_BBF.git
cd parser_BBF

# Создание и активация виртуального окружения
python -m venv venv
venv\Scripts\activate      # Windows
source venv/bin/activate  # Linux/macOS

# Установка зависимостей
pip install -r requirements.txt
`

### 2. Запуск сервера

`ash
uvicorn server:app --host 127.0.0.1 --port 8000 --reload
`

Откройте в браузере: http://127.0.0.1:8000

---

## ✨ Возможности портала

- 🏠 **Главная (Live Hub)**:
  - Автоматическое дерево поиска играющихся турниров БФБ
  - Кнопки быстрого перехода к матчам (LIVE 🔴, завершённым ✅ и ожидающимся ⏳)
  - Фоновый тумблер автообновления счетов каждые 30 секунд
- 📅 **Календарь**:
  - Поиск всех матчей турнира за выбранный диапазон дат
  - Фильтрация и мгновенный переход к детальному парсингу
- 🏀 **Разбор матча**:
  - Match Header со счётом по четвертям, зрителями, судьями и комиссаром
  - Интерактивные графики: прогрессия очков и Lead Tracker (разница в счёте)
  - Детальная статистика игроков и суммарная по командам
  - Полный Play-by-play лог событий (с фильтрацией и типами событий)
  - Хронология и классификация фолов (P, U, T, D, C, B, F)
  - Кнопки скачивания всех CSV-отчётов
- 👥 **Профиль команды**:
  - Заявочный ростер (игроки, позиции, рост, капитан, статус)
  - Тренерский штаб и персонал
  - Статистика за сезон (с автоматическим подтягиванием прошлого сезона, если в текущем мало игр)
- 📊 **Турнир**:
  - Интерактивный селектор этапов по ID сезона
  - Турнирная таблица (Standings) с расчётом очков и разницы
  - Шахматка результатов (CrossTable)

---

## 📁 Структура проекта

`
parser_BBF/
├── server.py             # Главный FastAPI бэкенд и REST API
├── comp_discovery.py     # Модуль обнаружения активных турниров БФБ
├── pbp_parser.py         # Парсер информации матча и Play-by-Play протокола
├── match_parser.py       # Парсер статистики матча (игроки и команды)
├── team_parser.py        # Парсер состава команды и сезонной статистики
├── stats_parser.py       # Расчёт турнирной таблицы и шахматки
├── foul_parser.py        # Парсинг фолов матча
├── game_tracker.py       # Математическая обработка хода матча
├── match_finder.py       # Поиск матчей в календаре
├── templates/
│   └── index.html        # HTML-шаблон портала
├── static/
│   ├── style.css         # Стили с адаптивным дизайном
│   └── app.js            # Логика клиента SPA (Vanilla JS + Chart.js)
├── requirements.txt      # Зависимости Python
├── Dockerfile            # Докер-файл для деплоя на Render
├── render.yaml           # Конфигурация Render Blueprint
├── Procfile              # Конфигурация для PaaS хостингов
└── README.md             # Документация проекта
`

---

## 🌐 REST API Endpoints

| Метод | Эндпоинт | Описание |
|---|---|---|
| GET | / | Главная страница веб-портала |
| GET | /api/comps/active | Активные турниры с ближайшими матчами |
| GET | /api/comps/refresh-live | Быстрое обновление счетов LIVE матчей |
| GET | /api/calendar | Календарь матчей по ID турнира |
| GET | /api/match/{id}/details | Полная статистика игроков и команд |
| GET | /api/match/{id}/summary | Шапка матча (счёт, четверти, судьи) |
| GET | /api/match/{id}/charts-data | Точки времени и счета для Chart.js |
| GET | /api/match/{id}/pbp | Хронологический Play-by-play лог |
| GET | /api/match/{id}/fouls | Список всех фолов матча |
| GET | /api/match/{id}/download/{type} | Скачивание CSV (players, 	eams, pbp, ouls, info) |
| GET | /api/team/{id}/parse | Ростер, тренеры и статистика команды |
| GET | /api/tournament/stages | Поиск этапов турнира по ID сезона |
| GET | /api/tournament/calculate | Расчёт Standings и CrossTable |

---

## 📊 Форматы выходных данных и CSV

Все выгружаемые файлы сохраняются в кодировке utf-8-sig для корректного открытия в Microsoft Excel и Google Sheets:
- match_<ID>_players.csv — статистика каждого игрока
- match_<ID>_teams_total.csv — командная статистика
- match_<ID>_info.csv — паспорт матча
- match_<ID>_pbp.csv — протокол каждого игрового действия
- match_<ID>_fouls.csv — таблица фолов
- 	eam_<ID>_roster.csv — заявочный лист команды
- 	eam_<ID>_coaches.csv — тренерский штаб
- 	eam_<ID>_stats_<COMP_ID>.csv — сезонная статистика игроков
- standings_<ID>_<этап>.csv — турнирная таблица
- crosstable_<ID>_<этап>.csv — матрица шахматки
