FROM python:3.11-slim

WORKDIR /app

# CrewAI ставится для онлайн-режима. Оффлайн-планировщик работает и без него,
# поэтому сборку не валим, если установка тяжёлых зависимостей не удалась.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt || \
    echo "WARN: crewai не установился — будет работать оффлайн-режим"

COPY . .

EXPOSE 5182
CMD ["python", "main.py"]
