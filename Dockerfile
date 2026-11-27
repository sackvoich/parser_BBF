# Лёгкий образ для Render Free Tier (512 MB RAM)
# matplotlib НЕ нужен серверу (графики рисует Chart.js на клиенте),
# build-essential не нужен — для всех зависимостей есть binary wheels.
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py api_client.py game_math.py match_parser.py pbp_parser.py \
     foul_parser.py team_parser.py stats_parser.py comp_discovery.py ./
COPY static/ static/
COPY templates/ templates/

ENV PORT=10000
EXPOSE 10000

CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${PORT}"]
