FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY pyproject.toml .
RUN pip install --no-cache-dir -e .

# Copy source
COPY src/ src/
COPY configs/ configs/
COPY scripts/ scripts/
COPY Makefile .

# Create data dir
RUN mkdir -p /app/data /app/output

ENV PYTHONPATH=/app
ENV DATABASE_URL=sqlite:///./data/trading.db

CMD ["python", "scripts/run_paper.py", "configs/alpaca_paper.yaml"]
