FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BUDGET_DB=/data/budget.db

WORKDIR /app
COPY pyproject.toml README.md ./
COPY budgetma ./budgetma
RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 1000 app \
    && mkdir /data && chown app:app /data

USER app
VOLUME /data
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"

ENTRYPOINT ["budget"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
