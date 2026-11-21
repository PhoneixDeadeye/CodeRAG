# Stage 1: Build the React app
FROM node:22-alpine AS builder

WORKDIR /app

# Copy package files first for better layer caching
COPY package*.json ./
RUN npm ci --no-audit --no-fund

# Copy source and build
COPY . .
RUN npm run build

# Stage 2: Serve with nginx
FROM nginx:1.30.7-alpine3.24

# Remove default nginx config
RUN rm /etc/nginx/conf.d/default.conf

# Add custom nginx config
COPY --from=builder /app/nginx.conf /etc/nginx/conf.d/default.conf

# Fail the image build if proxy/rate-limit/security directives are invalid.
RUN nginx -t

# Copy built assets from builder
COPY --from=builder /app/dist /usr/share/nginx/html

# Expose port 80
EXPOSE 80

# nginx runs as non-root by default in alpine
CMD ["nginx", "-g", "daemon off;"]
