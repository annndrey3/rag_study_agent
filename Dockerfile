# Единый образ платформы: содержит пакеты core + processor верхнего уровня.
# Используется двумя сервисами (orchestrator=brain, study-agent=worker) —
# разными командами запуска.
FROM python:3.11-slim

WORKDIR /app

# Системные зависимости:
#  - tesseract (+ ukr/rus/eng) для OCR,
#  - ghostscript для OCRmyPDF, qpdf для pikepdf,
#  - fonts-dejavu-core — кириллица в экспортируемых PDF (reportlab).
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-ukr \
        tesseract-ocr-rus \
        tesseract-ocr-eng \
        ghostscript \
        qpdf \
        pngquant \
        unpaper \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Зависимости в два слоя: тяжёлый processor (markitdown[all] и т.д.) кэшируется
# отдельно и не пересобирается при правках лёгких зависимостей core.
COPY agents/study/requirements.txt /app/req-processor.txt
RUN pip install --no-cache-dir -r /app/req-processor.txt
COPY core/requirements.txt /app/req-core.txt
RUN pip install --no-cache-dir -r /app/req-core.txt

# Пакеты и точки входа (верхний уровень для чистых импортов import core / import processor).
COPY core /app/core
COPY agents/study/processor /app/processor
COPY webui /app/webui
COPY agents/study/agent.py /app/worker.py
COPY agents/orchestrator/main.py /app/brain.py

ENV WORKSPACE=/app/workspace \
    PYTHONUNBUFFERED=1

# По умолчанию — воркер. Оркестратор переопределяет команду в docker-compose.
CMD ["python", "worker.py"]
