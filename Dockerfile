FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt && useradd -m fan && mkdir /data && chown fan /data
COPY backend/*.py backend/
COPY frontend/ frontend/
USER fan
ENV DATABASE=/data/match.sqlite PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=5s --start-period=45s --retries=3 \
  CMD ["python","-c","import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/api/ready',timeout=4).close()"]
CMD ["python","-m","backend.server"]
