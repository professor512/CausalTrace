FROM python:3.11-slim
WORKDIR /app

# Dependencies first so rebuilds reuse the cached layer (root requirements.txt)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]