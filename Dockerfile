FROM python:3.12-slim

WORKDIR /app

# Install curl for the healthcheck and clean up apt cache
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies first (cached layer)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project code, contracts, and saved benchmark results
COPY app.py .
COPY contracts/ ./contracts/
COPY src/ ./src/
COPY results/ ./results/

EXPOSE 8501

HEALTHCHECK CMD curl --fail http://localhost:8501/_stcore/health || exit 1

# Respect dynamic $PORT if provided by cloud hosts (defaults to 8501)
CMD ["sh", "-c", "streamlit run app.py --server.port=${PORT:-8501} --server.address=0.0.0.0 --server.headless=true"]