FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd --system folio && useradd --system --gid folio folio
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=folio:folio . .
USER folio
EXPOSE 8004
CMD ["gunicorn", "core.wsgi:application", "--bind", "0.0.0.0:8004", "--workers", "1", "--threads", "4", "--timeout", "45", "--access-logfile", "-", "--error-logfile", "-"]
