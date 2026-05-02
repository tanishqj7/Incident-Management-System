FROM python:3.12-slim

# /app is the project root — backend/ will live at /app/backend/
WORKDIR /app

# System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev curl && rm -rf /var/lib/apt/lists/*

# Install deps first (better layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy entire backend package into /app/backend/
COPY . ./backend/

EXPOSE 8000

# uvicorn resolves backend.main:app → /app/backend/main.py ✓
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--loop", "asyncio"]