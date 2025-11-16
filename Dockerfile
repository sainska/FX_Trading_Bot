FROM python:3.9-slim

WORKDIR /app

# Copy requirements and app
COPY requirements.txt .
COPY src/ ./src/
COPY docker/entrypoint.sh .

# Create a requirements file for Linux builds that excludes MetaTrader5 (Windows-only)
RUN grep -i -v '^MetaTrader5' requirements.txt > requirements_linux.txt || true

# Install dependencies (without MetaTrader5)
RUN pip install --no-cache-dir -r requirements_linux.txt

RUN chmod +x entrypoint.sh

# NOTE: runtime MetaTrader5 functionality will NOT work in this Linux image.
ENV SKIP_MT5=1
ENTRYPOINT ["./entrypoint.sh"]