FROM python:3.12-slim
RUN pip install --no-cache-dir google-cloud-storage==2.18.2
COPY main.py /app/main.py
WORKDIR /app
RUN useradd --create-home --uid 10001 app
USER app
CMD ["python", "main.py"]
