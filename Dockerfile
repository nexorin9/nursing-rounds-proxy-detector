# 护理巡房代填检测器 - Docker 构建文件
# 基于 Python 3.10-slim 镜像

FROM python:3.10-slim

# 设置工作目录
WORKDIR /app

# 先复制依赖文件，安装后再复制源码（利用 Docker 缓存层）
COPY requirements.txt .

# 安装依赖
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目所有文件到容器
COPY . .

# 暴露 Flask 服务端口
EXPOSE 8765

# 启动命令：使用 CLI serve 命令启动服务
ENTRYPOINT ["python", "-m", "src.cli", "serve"]

# 默认参数：绑定到 0.0.0.0 以支持外部访问
CMD ["--host", "0.0.0.0"]