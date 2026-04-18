# ---------- 1. Dependencies ----------
FROM node:20-slim AS deps

WORKDIR /app

# Install only production dependencies (later reused)
COPY package.json package-lock.json* ./
RUN npm ci



# ---------- 2. Builder ----------
FROM node:20-slim AS builder

WORKDIR /app

ARG NEXT_PUBLIC_APP_URL=""
ARG NEXT_PUBLIC_API_URL=""
ARG NEXT_PUBLIC_WS_URL=""

ENV NODE_ENV=production
ENV NEXT_PUBLIC_APP_URL=$NEXT_PUBLIC_APP_URL
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
ENV NEXT_PUBLIC_WS_URL=$NEXT_PUBLIC_WS_URL

# Copy deps from previous stage
COPY --from=deps /app/node_modules ./node_modules

# Copy source
COPY . .

# Standalone runner copies /app/public; create dir when the repo has no public/ yet
RUN mkdir -p public

# Build the Next.js app
RUN npm run build



# ---------- 3. Runner ----------
FROM node:20-slim AS runner

WORKDIR /app

ARG NEXT_PUBLIC_APP_URL=""
ARG NEXT_PUBLIC_API_URL=""
ARG NEXT_PUBLIC_WS_URL=""

ENV NODE_ENV=production
ENV NEXT_PUBLIC_APP_URL=$NEXT_PUBLIC_APP_URL
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
ENV NEXT_PUBLIC_WS_URL=$NEXT_PUBLIC_WS_URL

# Create non-root user (recommended for security)
RUN useradd -m nextjs

# Copy only required files from builder
# If using Next.js standalone output (recommended)
COPY --from=builder /app/.next/standalone ./
COPY --from=builder /app/.next/static ./.next/static

# Switch to non-root user
USER nextjs

EXPOSE 3000

CMD ["node", "server.js"]
