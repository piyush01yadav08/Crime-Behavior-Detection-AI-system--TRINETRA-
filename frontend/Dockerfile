FROM node:22-alpine AS build

WORKDIR /app
COPY package*.json ./
RUN npm ci

COPY . .
ARG VITE_API_URL=/api/v1
ARG VITE_WS_URL=
ARG VITE_STREAM_URL=/api/v1/stream
ARG VITE_ENABLE_WEBSOCKET=true
ENV VITE_API_URL=$VITE_API_URL \
    VITE_WS_URL=$VITE_WS_URL \
    VITE_STREAM_URL=$VITE_STREAM_URL \
    VITE_ENABLE_WEBSOCKET=$VITE_ENABLE_WEBSOCKET

RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
