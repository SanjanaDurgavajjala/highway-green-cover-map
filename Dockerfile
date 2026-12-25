FROM python:3.12-slim

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY db ./db
COPY data ./data

EXPOSE 8000
# Load the sample data (safe to repeat), then start the API.
CMD ["sh", "-c", "python scripts/load_data.py && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
