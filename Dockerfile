# Self-hosting image. Secrets come from the environment (docker run --env-file), never
# from the image. Migrations run at start; the app then serves on port 8501.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN useradd --create-home --uid 10001 toolkit && chown -R toolkit /app
USER toolkit

EXPOSE 8501
# The slim image has no curl: check Streamlit's health endpoint with Python.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4).status == 200 else 1)"

CMD ["sh", "-c", "python scripts/migrate.py && exec streamlit run app.py --server.port=8501 --server.address=0.0.0.0"]
