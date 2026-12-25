FROM python:3.13-slim
WORKDIR /app
COPY *.py ./
COPY web ./web
COPY assets ./assets
ENV ROLLCALL_DATA=/data ROLLCALL_NO_BROWSER=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
VOLUME /data
CMD ["python", "rollcall.py"]
