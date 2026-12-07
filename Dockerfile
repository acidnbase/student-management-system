#1. Start with an official, leightweight Python linux image
FROM python:3.12-slim

#2. Python environment settings
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

#3. Set working directory
WORKDIR /app

#4. Copy requirements
COPY requirements.txt .

#5. Install dependencies
RUN pip install --no-cache-dir -r requirements.txt 

#6. Copy application code
COPY . .

#7. Create non root user
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

#8. Application port
EXPOSE 5000

#9. Start Flask using Gunicorn
CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 app:create_app()"]