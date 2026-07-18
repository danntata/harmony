FROM node:22-alpine
RUN npm install -g pnpm@9

WORKDIR /app
# Frozen lockfile (release gate): image builds must be reproducible — the
# lockfile-less float bit us once (see docs memory: head-hydration hunt).
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY apps/web/ ./

ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL \
    NEXT_TELEMETRY_DISABLED=1

RUN pnpm build

EXPOSE 3000
CMD ["pnpm", "start"]
