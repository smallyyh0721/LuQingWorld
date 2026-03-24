FROM node:20-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build


FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app/ ./app/
COPY run.py .
COPY data/ ./data/
COPY frontend/ ./frontend/
COPY --from=frontend-builder /frontend/dist ./frontend/dist

# Create data directories
RUN mkdir -p /app/data/images /app/data/personas

# Expose port
EXPOSE 8000

# Run the application
CMD ["python", "run.py"]
