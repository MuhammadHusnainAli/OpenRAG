# The admin API: the backend's image (docker-compose.yml passes it in) plus its own routes.
FROM backend
COPY admin_api ./admin_api
USER root
RUN install -d -o appuser /gateway
USER appuser
CMD ["uvicorn", "admin_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--no-access-log", "--timeout-graceful-shutdown", "30"]
