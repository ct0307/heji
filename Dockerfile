FROM node:24-slim AS base
WORKDIR /app
ENV NODE_ENV=production

FROM base AS deps-dev
COPY package.json package-lock.json ./
COPY apps/api/package.json apps/api/package.json
COPY apps/web/package.json apps/web/package.json
COPY packages/contracts/package.json packages/contracts/package.json
COPY packages/domain/package.json packages/domain/package.json
RUN npm ci --ignore-scripts

FROM deps-dev AS web-build
COPY tsconfig.json ./
COPY packages/ packages/
COPY apps/web/ apps/web/
RUN npm run build --workspace @heji/web

FROM base AS deps-prod
COPY package.json package-lock.json ./
COPY apps/api/package.json apps/api/package.json
COPY apps/web/package.json apps/web/package.json
COPY packages/contracts/package.json packages/contracts/package.json
COPY packages/domain/package.json packages/domain/package.json
RUN npm ci --omit=dev --ignore-scripts --workspace @heji/api --include-workspace-root

FROM base AS api
COPY --from=deps-prod --chown=node:node /app/node_modules ./node_modules
COPY --chown=node:node package.json ./
COPY --chown=node:node packages/ ./packages/
COPY --chown=node:node apps/api/ ./apps/api/
COPY --chown=node:node database/ ./database/
USER node
EXPOSE 3001
HEALTHCHECK --interval=15s --timeout=3s --start-period=15s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:'+(process.env.PORT||3001)+'/readyz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"]
CMD ["node", "apps/api/src/server.ts"]

FROM nginx:1.27-alpine AS web
COPY --from=web-build /app/apps/web/dist /usr/share/nginx/html
COPY deploy/nginx/heji-prod.conf.template /etc/nginx/templates/heji-prod.conf.template
COPY deploy/nginx/security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY deploy/nginx/proxy-headers.conf /etc/nginx/snippets/proxy-headers.conf
EXPOSE 80 443
HEALTHCHECK --interval=20s --timeout=3s --start-period=10s --retries=3 \
  CMD ["sh", "-c", "test -s /var/run/nginx.pid && wget -q --no-check-certificate -O /dev/null --header=\"Host: ${APP_DOMAIN}\" https://127.0.0.1/healthz"]
