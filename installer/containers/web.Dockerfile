# Web container: Next.js standalone server. Build context: repository root.
# UNTESTED: not built yet (no Linux build machine on the dev PC, see docs/packaging-trial.md).
FROM node:26.14.0-trixie-slim AS build
WORKDIR /src
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/ ./
# Rewrites (/api -> API container) are fixed at build time.
ENV REM_API_URL=http://api:8000 NEXT_TELEMETRY_DISABLED=1
RUN mkdir -p public && npm run build \
 && cp -r public .next/standalone/ \
 && cp -r .next/static .next/standalone/.next/ \
 && rm -f .next/standalone/.env .next/standalone/.env.production

FROM node:26.14.0-trixie-slim
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0 REM_API_URL=http://api:8000
WORKDIR /opt/remfoundry/web
COPY --from=build --chown=node:node /src/.next/standalone ./
USER node
EXPOSE 3000
CMD ["node", "server.js"]
