# Dockerfile для деплоя на Render
FROM python:3.11-slim

WORKDIR /app

# Установка системных зависимостей для сборки и matplotlib
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Копирование зависимостей и установка
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копирование исходного кода
COPY . .

# Переменная окружения для порта (Render передает PORT автоматически)
ENV PORT=10000
EXPOSE 10000

# Запуск через uvicorn
CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${PORT}"]
