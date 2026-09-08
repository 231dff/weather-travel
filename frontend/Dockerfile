# ========== 构建阶段 ==========
FROM node:20-alpine AS builder

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json* ./

# 使用国内 npm 镜像，避免构建时网络抖动；失败时自动重试一次
RUN npm config set registry https://registry.npmmirror.com \
    && npm ci --silent || npm ci --silent

COPY frontend/ .

RUN npm run build

# ========== 运行阶段 (nginx) ==========
FROM nginx:1.27-alpine AS runtime

# 复制构建产物
COPY --from=builder /app/dist /usr/share/nginx/html

# 复制 nginx 配置
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
