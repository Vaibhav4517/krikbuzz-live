FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m fan && mkdir /data && chown fan /data
COPY *.py ./
COPY public/ public/
USER fan
ENV DATABASE=/data/match.sqlite PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["python","server.py"]
