FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# Serves the app and proxies /api, so browser and API share one origin.
FROM nginxinc/nginx-unprivileged:1.29-alpine
COPY nginx/limits.envsh /docker-entrypoint.d/10-limits.envsh
COPY nginx/security-headers.conf /etc/nginx/security-headers.conf
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
