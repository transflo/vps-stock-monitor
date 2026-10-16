# ── Stage 1: Build frontend ──────────────────────────────────
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ── Stage 2: xray binary + geo data ──────────────────────────
FROM teddysun/xray:latest AS xray

# ── Stage 3: Runtime (Python backend) ────────────────────────
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FLASK_APP=web.py \
    FLASK_ENV=production \
    HOST=0.0.0.0 \
    PORT=5000

WORKDIR /app

# 系统依赖（同一层内清理 apt 缓存）
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

# Python 依赖
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

# xray 可执行文件与 geo 数据
COPY --from=xray /usr/bin/xray /usr/local/bin/xray
RUN chmod +x /usr/local/bin/xray
COPY --from=xray /usr/share/xray/ /usr/share/xray/

# 复制后端代码及项目文件
COPY . /app/

# 复制前端构建产物
COPY --from=frontend /app/frontend/dist /app/frontend/dist

# 数据目录（挂载点）
RUN mkdir -p /app/data

EXPOSE 5000

CMD ["python", "web.py"]
