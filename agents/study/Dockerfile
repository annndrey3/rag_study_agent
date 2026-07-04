FROM python:3.11-slim

WORKDIR /app

# Системные зависимости: OCR (tesseract + языки), ghostscript для OCRmyPDF,
# qpdf для pikepdf, и оптимизаторы для сжатия.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-rus \
        tesseract-ocr-eng \
        ghostscript \
        qpdf \
        pngquant \
        unpaper \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["python", "agent.py"]
