"""
Flask应用入口 - 护理巡房代填检测器
整合数据加载、规则引擎、API路由和Web静态文件
"""

import os
import sys

# 获取项目根目录并添加到 Python 路径
# 确保可以正确导入 src 模块
_project_root = os.path.dirname(os.path.abspath(__file__))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from src.api import create_app, register_routes


def make_app():
    """
    创建并配置完整的 Flask 应用

    Returns:
        配置好的 Flask 应用实例
    """
    app = create_app()

    # 配置静态文件路径
    web_dir = os.path.join(_project_root, 'web')
    if os.path.isdir(web_dir):
        app.static_folder = web_dir
        app.static_url_path = ''
    else:
        # 尝试相对路径（当从项目子目录运行时）
        alt_web_dir = os.path.join(os.getcwd(), 'web')
        if os.path.isdir(alt_web_dir):
            app.static_folder = alt_web_dir
            app.static_url_path = ''

    # 注册 API 路由
    register_routes(app)

    # 添加根路由，返回 index.html
    @app.route('/')
    def index():
        if os.path.exists(os.path.join(app.static_folder, 'index.html')):
            return app.send_static_file('index.html')
        else:
            return "未找到 index.html，请确保 web 目录存在", 404

    return app


# 创建应用实例（供 CLI serve 命令使用）
app = make_app()


if __name__ == '__main__':
    print("=" * 50)
    print("护理巡房代填检测器 - Flask 服务")
    print("=" * 50)
    print(f"服务地址: http://127.0.0.1:8765")
    print(f"API 文档: http://127.0.0.1:8765/api/health")
    print("-" * 50)
    print("按 Ctrl+C 停止服务")
    print("=" * 50)

    app.run(host='127.0.0.1', port=8765, debug=True)