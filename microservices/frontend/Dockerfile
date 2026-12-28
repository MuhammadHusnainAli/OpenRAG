FROM node:22-alpine AS build
WORKDIR /app
# built from microservices/: both frontends share one lockfile
COPY package.json package-lock.json ./
COPY frontend/package.json frontend/
COPY admin-frontend/package.json admin-frontend/
RUN npm ci --no-audit --no-fund
COPY frontend frontend
RUN npm run build --workspace @openrag/frontend

# Serves the app and proxies /api, so browser and API share one origin.
FROM nginxinc/nginx-unprivileged:1.29-alpine
COPY frontend/nginx/limits.envsh /docker-entrypoint.d/10-limits.envsh
COPY frontend/nginx/security-headers.conf /etc/nginx/security-headers.conf
COPY frontend/nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/frontend/dist /usr/share/nginx/html
EXPOSE 8080
