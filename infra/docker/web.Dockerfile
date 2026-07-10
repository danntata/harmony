FROM node:22-alpine
RUN npm install -g pnpm@9

WORKDIR /app
COPY apps/web/package.json ./
RUN pnpm install

COPY apps/web/ ./

ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ARG NEXT_PUBLIC_BRAND_NAME="Harmony Capital"
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL \
    NEXT_PUBLIC_BRAND_NAME=$NEXT_PUBLIC_BRAND_NAME \
    NEXT_TELEMETRY_DISABLED=1

RUN pnpm build

EXPOSE 3000
CMD ["pnpm", "start"]
