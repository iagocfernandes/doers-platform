FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt && useradd --uid 10001 --create-home panel
COPY backend/ /app/backend/
COPY dist/ /app/dist/
USER panel
EXPOSE 4188
CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "4188", "--no-access-log", "--proxy-headers"]
