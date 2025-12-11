
FROM python:3.12-slim


WORKDIR /app


RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*



RUN pip install --no-cache-dir python-dotenv


COPY requirements.txt .


RUN pip install --no-cache-dir -r requirements.txt || true

COPY . .


ENV STREAMLIT_SERVER_HEADLESS=true
ENV STREAMLIT_SERVER_ADDRESS=0.0.0.0
ENV STREAMLIT_SERVER_PORT=8501

EXPOSE 8501


CMD ["streamlit", "run", "streamlit_app.py"]
