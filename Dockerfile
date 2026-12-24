FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY core.py writing.py mcp_app.py server.py rules.py table.py adventure_server.py ./
ENV HOST=0.0.0.0 PORT=8000 STORY_DB=/data/stories.db
VOLUME /data
# For the adventure instead: docker run ... python adventure_server.py
CMD ["python", "server.py"]
