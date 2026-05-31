FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .
COPY ssh_server.py .

EXPOSE 80 2222

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "80"]
