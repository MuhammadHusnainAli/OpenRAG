FROM node:22-alpine AS build
WORKDIR /app
# built from microservices/: both frontends share one lockfile
COPY package.json package-lock.json ./
COPY frontend/package.json frontend/
COPY admin-frontend/package.json admin-frontend/
RUN npm ci --no-audit --no-fund
COPY frontend frontend
RUN npm run build --workspace @openrag/frontend

# Serves the app's files; the gateway puts it on one origin with the API.
FROM nginxinc/nginx-unprivileged:1.29-alpine
COPY frontend/nginx/security-headers.conf /etc/nginx/security-headers.conf
COPY frontend/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/frontend/dist /usr/share/nginx/html
EXPOSE 8080
