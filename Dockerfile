# ─────────────────────────────────────────────────────────────────────────────
# CareerCompass – Render Free Tier Dockerfile
# Base: python:3.11-slim   (does NOT include Tesseract)
# Tesseract is installed via apt so OCR works on scanned PDFs.
# Target RAM: 512 MB (Render free).  See DEPLOYMENT.md for budget breakdown.
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.11-slim

# ── system packages ───────────────────────────────────────────────────────────
# tesseract-ocr     - needed by pytesseract for OCR fallback on image-based PDFs
# tesseract-ocr-eng - English language data (kept minimal; no other lang packs)
# libgl1            - required by PyMuPDF (fitz) for rendering
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        libgl1 \
        libglib2.0-0 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV FLASK_ENV=production \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Render assigns PORT at runtime; gunicorn.conf.py reads it.
EXPOSE 10000

CMD ["gunicorn", "--config", "gunicorn.conf.py", "app:app"]
