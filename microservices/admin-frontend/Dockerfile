FROM node:22-alpine AS build
WORKDIR /app
# built from microservices/: both frontends share one lockfile, and the portal uses the app's
# components and styles
COPY package.json package-lock.json ./
COPY frontend/package.json frontend/
COPY admin-frontend/package.json admin-frontend/
RUN npm ci --no-audit --no-fund
COPY frontend frontend
COPY admin-frontend admin-frontend
RUN npm run build --workspace @openrag/admin-frontend

# Serves the portal at /admin/. On its own port it also passes /api on to the admin API.
FROM nginxinc/nginx-unprivileged:1.29-alpine
COPY frontend/nginx/security-headers.conf /etc/nginx/security-headers.conf
COPY admin-frontend/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/admin-frontend/dist /usr/share/nginx/html/admin
EXPOSE 8080
