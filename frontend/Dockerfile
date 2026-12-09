# Stage 1: Build the React app
FROM node:26-alpine@sha256:454d0b047f8c94058fee4e5c4c05c6ff84eb61989321c334cbb6f343f295a9eb AS builder

WORKDIR /app

# Copy package files first for better layer caching
COPY package*.json ./
RUN npm ci --no-audit --no-fund

# Copy source and build
COPY . .
RUN npm run build

# Stage 2: Serve with nginx
FROM nginx:1.30.7-alpine3.24@sha256:caf4e1e032a20f9c3c5e28fc7f25ffd768ad8677b4975c54193075997b3a97e3

# Remove default nginx config
RUN rm /etc/nginx/conf.d/default.conf

# Add custom nginx config
COPY --from=builder /app/nginx.conf /etc/nginx/conf.d/default.conf

# Fail the image build if proxy/rate-limit/security directives are invalid.
RUN nginx -t

# Copy built assets from builder
COPY --from=builder /app/dist /usr/share/nginx/html

# Keep the master process and workers unprivileged.
RUN sed -Ei -e '/^[[:space:]]*user[[:space:]]/d' -e 's|^[[:space:]]*pid[[:space:]]+[^;]+;|pid /tmp/nginx.pid;|' /etc/nginx/nginx.conf \
    && grep -q '^pid /tmp/nginx.pid;' /etc/nginx/nginx.conf \
    && chown -R nginx:nginx /var/cache/nginx
RUN apk add --no-cache --upgrade 'libxml2>=2.13.9-r3'
USER nginx
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD wget -q -O /dev/null http://127.0.0.1:8080/
CMD ["nginx", "-g", "daemon off;"]
