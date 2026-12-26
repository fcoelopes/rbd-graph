# Stage 1: Build
FROM node:20-alpine AS build

WORKDIR /app

# Copy dependency files first to leverage Docker cache
COPY package*.json ./

# Install dependencies
RUN npm ci

# Copy the rest of the application source
COPY . .

# Run the build process
RUN npm run build

# Stage 2: Production
FROM nginxinc/nginx-unprivileged:1.27-alpine

USER root
RUN rm -f /docker-entrypoint.d/10-listen-on-ipv6-by-default.sh

# Copy built assets from the build stage
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Expose the unprivileged Nginx port.
EXPOSE 8080

USER 101

CMD ["nginx", "-g", "daemon off;"]
