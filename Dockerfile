FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    SMARTGRID_STORAGE_MODE=session SMARTGRID_DB_PATH=/data/smartgrid.sqlite3 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 smartgrid \
    && install -d -o smartgrid -g smartgrid /data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY src ./src
COPY .streamlit/config.toml ./.streamlit/config.toml
COPY data/processed/grid_hourly_v2.csv.gz ./data/processed/
COPY models/grid_v2.joblib models/grid_v2.sha256 ./models/
COPY reports/v2_* reports/v21_* reports/v3_* ./reports/
USER smartgrid
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD ["python", "-c", "import urllib.request; assert urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4).status == 200"]
CMD ["python", "-m", "streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.headless=true"]
