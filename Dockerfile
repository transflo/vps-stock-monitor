# ── Stage 1: Build frontend ──────────────────────────────────
FROM node:20-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# ── Stage 2: Python backend ─────────────────────────────────
FROM python:3.9-slim

WORKDIR /app

# 安装 Python 依赖
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt

# 复制后端代码和其余文件
COPY . /app/

# 复制前端构建产物
COPY --from=frontend /app/frontend/dist /app/frontend/dist

# 设置环境变量
ENV FLASK_APP=web.py
ENV FLASK_ENV=production

EXPOSE 5000

CMD ["python", "web.py"]
