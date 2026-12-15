FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MIZAN_ENV=production
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --requirement requirements.txt \
    && groupadd --system mizan \
    && useradd --system --gid mizan --no-create-home mizan
COPY manage.py .
COPY accounts accounts
COPY config config
COPY ledger ledger
COPY templates templates
COPY static static
RUN mkdir staticfiles \
    && chown mizan:mizan staticfiles
USER mizan
EXPOSE 8000
CMD ["sh", "-c", "python manage.py collectstatic --noinput && exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 3 --timeout 45 --max-requests 1000 --max-requests-jitter 100"]
