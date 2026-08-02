# --- CausalTrace API image (stub, CT-0.2.6) ---

# Start from a small official Python image. Everything below is layered
# on top of this — the app never touches whatever Python is on the host.
FROM python:3.11-slim

# Directory inside the container where our code will live.
WORKDIR /app

# Copy just the dependency list first (not the code yet). Docker caches
# each step — as long as requirements.txt doesn't change, rebuilds skip
# the slow "pip install" step and reuse the cached layer. Big time saver
# once you're rebuilding this dozens of times a day.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Now copy the actual application code.
COPY . .

# Document which port the app listens on (informational; doesn't
# actually publish it — that happens in docker-compose.yml).
EXPOSE 8000

# The command that runs when the container starts.
# --reload watches for file changes, handy for local dev.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
