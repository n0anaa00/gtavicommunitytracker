FROM python:3.9-slim

WORKDIR /app/kuksa

COPY src/kuksa/requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY src/kuksa/mqtt_to_kuksa.py .

CMD ["python", "mqtt_to_kuksa.py"]