FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt core.py rules.py table.py server.py ./
RUN pip install --no-cache-dir -r requirements.txt
ENV HOST=0.0.0.0 PORT=8000 STORY_DB=/data/stories.db
VOLUME /data
CMD ["python", "server.py"]
