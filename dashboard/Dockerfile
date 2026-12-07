# CausalTrace dashboard image (CT-3.6.1).
#
# Stage 1 builds the React app with Vite; stage 2 serves the static files with
# nginx, which also proxies /api/* to the api service and adds the X-API-Key
# header there, so no key is compiled into the JavaScript bundle.
# Build context: dashboard/ (see dashboard/.dockerignore).

# ---- build ----
FROM node:22-alpine AS build
WORKDIR /app

# Dependencies first, so editing source files doesn't re-run npm ci
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .
RUN npm run build

# ---- serve ----
FROM nginx:1.29-alpine

# The official image runs envsubst on /etc/nginx/templates/*.template at start
# (only variables that are set, so nginx's own $uri etc. are left alone).
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html

ENV API_UPSTREAM=api:8000 \
    DASHBOARD_API_KEY=

EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
