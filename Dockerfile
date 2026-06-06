FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY . .

# Create directories for persistence
RUN mkdir -p kb_store out

# Expose port
EXPOSE 8080

# Set environment variables
ENV QA_LLM_PROVIDER=openrouter
ENV QA_KB_DIR=/app/kb_store
ENV QA_OUTPUT_DIR=/app/out

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
  CMD curl -f http://localhost:8080/health || exit 1

# Run application
CMD ["python", "main.py"]
