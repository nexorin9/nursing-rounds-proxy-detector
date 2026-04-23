"""
Flask REST API - 护理巡房代填检测器
提供分析、查询、统计和配置管理接口
"""

import os
import tempfile
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from typing import List, Dict, Any, Optional

from .data_loader import (
    load_rounds_csv,
    load_vitals_csv,
    load_schedules_csv,
    DataLoadError,
    EmptyCSVError,
    CSVEncodingError,
    InvalidCSVFormatError,
)
from .engine import ProxyFillerEngine
from .config import DEFAULT_CONFIG, load_config, validate_config
from .output import format_ledger_json, CASE_TYPE_LABELS, SEVERITY_LABELS


# Flask 应用（由 app.py 整合时使用）
def create_app():
    """创建并配置 Flask 应用"""
    app = Flask(__name__)
    CORS(app)  # 启用 CORS 支持
    return app


# 全局状态存储
class AnalysisStore:
    """存储最近一次分析结果"""
    def __init__(self):
        self.cases: List[Any] = []
        self.summary: Dict[str, Any] = {}
        self.last_config: Dict[str, Any] = DEFAULT_CONFIG.copy()

    def set_results(self, cases: List[Any], summary: Dict[str, Any], config: Dict[str, Any]):
        self.cases = cases
        self.summary = summary
        self.last_config = config

    def get_cases(
        self,
        min_severity: Optional[str] = None,
        case_types: Optional[List[str]] = None,
        page: int = 1,
        per_page: int = 20
    ) -> Dict[str, Any]:
        """
        获取过滤后的案例列表，支持分页

        Args:
            min_severity: 最低严重程度 ('HIGH' 或 'MEDIUM')
            case_types: 要保留的案例类型列表
            page: 页码（从1开始）
            per_page: 每页数量

        Returns:
            包含 cases 列表和分页信息的字典
        """
        filtered_cases = self.cases

        # 按严重程度过滤
        if min_severity:
            severity_order = {'HIGH': 0, 'MEDIUM': 1}
            min_level = severity_order.get(min_severity.upper(), 99)

            def meets_severity(case) -> bool:
                case_level = severity_order.get(case.severity.upper(), 99)
                return case_level <= min_level

            filtered_cases = [c for c in filtered_cases if meets_severity(c)]

        # 按类型过滤
        if case_types:
            case_types_upper = [ct.upper() for ct in case_types]
            filtered_cases = [c for c in filtered_cases if c.case_type.upper() in case_types_upper]

        # 计算分页
        total = len(filtered_cases)
        start = (page - 1) * per_page
        end = start + per_page
        paginated_cases = filtered_cases[start:end]

        return {
            'cases': [case.to_dict() for case in paginated_cases],
            'pagination': {
                'page': page,
                'per_page': per_page,
                'total': total,
                'pages': (total + per_page - 1) // per_page if per_page > 0 else 0
            },
            'filters': {
                'min_severity': min_severity,
                'case_types': case_types,
            }
        }

    def get_summary(self) -> Dict[str, Any]:
        """获取统计汇总"""
        return self.summary

    def get_config(self) -> Dict[str, Any]:
        """获取当前配置"""
        return self.last_config.copy()

    def set_config(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """设置配置"""
        validate_config(config)
        self.last_config.update(config)
        return self.last_config.copy()


# 全局分析结果存储
analysis_store = AnalysisStore()


# Flask 路由
def register_routes(app: Flask):
    """注册 API 路由"""

    @app.route('/api/analyze', methods=['POST'])
    def analyze():
        """
        POST /api/analyze
        上传CSV文件并执行分析

        请求格式: multipart/form-data
        - rounds: 巡房记录 CSV 文件
        - vitals: 体温单 CSV 文件
        - schedules: 排班表 CSV 文件

        返回: JSON 格式的分析结果
        """
        try:
            # 检查文件上传
            if 'rounds' not in request.files:
                return jsonify({'error': '缺少巡房记录文件 (rounds)'}), 400
            if 'vitals' not in request.files:
                return jsonify({'error': '缺少体温单文件 (vitals)'}), 400
            if 'schedules' not in request.files:
                return jsonify({'error': '缺少排班表文件 (schedules)'}), 400

            rounds_file = request.files['rounds']
            vitals_file = request.files['vitals']
            schedules_file = request.files['schedules']

            # 检查文件是否为空
            if rounds_file.filename == '':
                return jsonify({'error': '巡房记录文件名为空'}), 400
            if vitals_file.filename == '':
                return jsonify({'error': '体温单文件名为空'}), 400
            if schedules_file.filename == '':
                return jsonify({'error': '排班表文件名为空'}), 400

            # 保存上传的文件到临时目录
            with tempfile.TemporaryDirectory() as tmp_dir:
                rounds_path = os.path.join(tmp_dir, 'rounds.csv')
                vitals_path = os.path.join(tmp_dir, 'vitals.csv')
                schedules_path = os.path.join(tmp_dir, 'schedules.csv')

                rounds_file.save(rounds_path)
                vitals_file.save(vitals_path)
                schedules_file.save(schedules_path)

                # 加载数据
                try:
                    rounds = load_rounds_csv(rounds_path)
                    vitals = load_vitals_csv(vitals_path)
                    schedules = load_schedules_csv(schedules_path)
                except CSVEncodingError as e:
                    return jsonify({'error': str(e)}), 400
                except InvalidCSVFormatError as e:
                    return jsonify({'error': str(e)}), 400
                except EmptyCSVError as e:
                    return jsonify({'error': str(e)}), 400
                except Exception as e:
                    return jsonify({'error': f'数据加载失败: {str(e)}'}), 400

                # 检查数据是否为空
                if not rounds:
                    return jsonify({'error': '巡房记录数据为空，请检查文件格式'}), 400
                if not vitals:
                    return jsonify({'error': '体温单数据为空，请检查文件格式'}), 400
                if not schedules:
                    return jsonify({'error': '排班表数据为空，请检查文件格式'}), 400

                # 创建引擎并运行分析
                engine = ProxyFillerEngine(config=analysis_store.last_config)
                cases = engine.run(rounds, vitals, schedules)
                summary = engine.summary(cases)

                # 存储结果
                analysis_store.set_results(cases, summary, analysis_store.last_config)

                # 返回结果
                result = {
                    'success': True,
                    'total': len(cases),
                    'cases': [case.to_dict() for case in cases],
                    'summary': {
                        'total': summary['total'],
                        'by_severity': summary['by_severity'],
                        'by_type': {k: v for k, v in summary['by_type'].items()},
                        'by_type_and_severity': {k: dict(v) for k, v in summary['by_type_and_severity'].items()}
                    },
                    'message': f'分析完成，发现 {len(cases)} 条可疑记录'
                }

                return jsonify(result), 200

        except Exception as e:
            return jsonify({'error': f'分析失败: {str(e)}'}), 500

    @app.route('/api/cases', methods=['GET'])
    def get_cases():
        """
        GET /api/cases
        获取过滤后的案例列表，支持分页

        查询参数:
        - min_severity: 最低严重程度 ('HIGH' 或 'MEDIUM')
        - case_type: 案例类型 (可多个，用逗号分隔)
        - page: 页码（默认1）
        - per_page: 每页数量（默认20）

        返回: JSON 格式的案例列表和分页信息
        """
        try:
            # 检查是否有分析结果
            if not analysis_store.cases:
                return jsonify({'error': '暂无分析结果，请先调用 /api/analyze'}), 404

            # 解析查询参数
            min_severity = request.args.get('min_severity')
            case_type_str = request.args.get('case_type', '')
            case_types = [ct.strip() for ct in case_type_str.split(',') if ct.strip()] if case_type_str else None
            page = request.args.get('page', 1, type=int)
            per_page = request.args.get('per_page', 20, type=int)

            # 验证参数
            if page < 1:
                page = 1
            if per_page < 1:
                per_page = 20
            if per_page > 100:
                per_page = 100  # 限制最大每页数量

            # 获取过滤后的案例
            result = analysis_store.get_cases(
                min_severity=min_severity,
                case_types=case_types,
                page=page,
                per_page=per_page
            )

            return jsonify(result), 200

        except Exception as e:
            return jsonify({'error': f'获取案例失败: {str(e)}'}), 500

    @app.route('/api/summary', methods=['GET'])
    def get_summary():
        """
        GET /api/summary
        获取最近一次分析的统计汇总

        返回: JSON 格式的统计汇总
        """
        try:
            # 检查是否有分析结果
            if not analysis_store.summary:
                return jsonify({'error': '暂无分析结果，请先调用 /api/analyze'}), 404

            summary = analysis_store.get_summary()

            # 添加中文标签
            result = {
                'total': summary['total'],
                'by_severity': {
                    'HIGH': summary['by_severity'].get('HIGH', 0),
                    'MEDIUM': summary['by_severity'].get('MEDIUM', 0),
                },
                'by_type': {},
                'by_type_and_severity': {}
            }

            # 添加类型统计和中文标签
            for case_type, count in summary['by_type'].items():
                result['by_type'][CASE_TYPE_LABELS.get(case_type, case_type)] = count

            for case_type, severity_dict in summary['by_type_and_severity'].items():
                type_label = CASE_TYPE_LABELS.get(case_type, case_type)
                result['by_type_and_severity'][type_label] = {
                    SEVERITY_LABELS.get(sev, sev): cnt
                    for sev, cnt in severity_dict.items()
                }

            return jsonify(result), 200

        except Exception as e:
            return jsonify({'error': f'获取汇总失败: {str(e)}'}), 500

    @app.route('/api/config', methods=['GET', 'POST'])
    def config():
        """
        GET /api/config
        获取当前配置

        POST /api/config
        修改配置（JSON body）

        返回: JSON 格式的配置信息
        """
        try:
            if request.method == 'GET':
                return jsonify(analysis_store.get_config()), 200

            else:  # POST
                # 解析 JSON body
                if not request.is_json:
                    return jsonify({'error': '请求 Content-Type 应为 application/json'}), 400

                new_config = request.get_json()

                if not isinstance(new_config, dict):
                    return jsonify({'error': '配置应为 JSON 对象'}), 400

                # 验证并更新配置
                try:
                    updated_config = analysis_store.set_config(new_config)
                    return jsonify({
                        'success': True,
                        'config': updated_config,
                        'message': '配置已更新'
                    }), 200
                except ValueError as e:
                    return jsonify({'error': f'配置无效: {str(e)}'}), 400

        except Exception as e:
            return jsonify({'error': f'配置操作失败: {str(e)}'}), 500

    @app.route('/api/health', methods=['GET'])
    def health():
        """
        GET /api/health
        健康检查接口

        返回: JSON 格式的健康状态
        """
        return jsonify({
            'status': 'ok',
            'service': 'nursing-rounds-proxy-detector',
            'version': '1.0.0'
        }), 200


# 用于直接运行的开发服务器
if __name__ == '__main__':
    app = create_app()
    register_routes(app)
    print("启动 Flask API 服务器...")
    print("访问 http://127.0.0.1:8765 查看 API 文档")
    print("按 Ctrl+C 停止服务器")
    app.run(host='127.0.0.1', port=8765, debug=True)