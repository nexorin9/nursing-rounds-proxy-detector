"""
Flask API集成测试
测试所有 API 端点：/api/analyze、/api/cases、/api/summary、/api/config
"""

import pytest
import sys
import os

# 添加项目根目录到 Python 路径
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

# 读取样例数据文件路径
SAMPLE_ROUNDS = os.path.join(_project_root, 'data', 'sample_rounds.csv')
SAMPLE_VITALS = os.path.join(_project_root, 'data', 'sample_vitals.csv')
SAMPLE_SCHEDULES = os.path.join(_project_root, 'data', 'sample_schedules.csv')


@pytest.fixture
def client():
    """创建 Flask 测试客户端"""
    from app import make_app
    from src.api import analysis_store

    app = make_app()
    app.config['TESTING'] = True

    # 清除之前的分析结果，确保测试隔离
    analysis_store.cases = []
    analysis_store.summary = {}

    with app.test_client() as client:
        yield client


@pytest.fixture
def analyze_and_get_cases(client):
    """执行分析并返回 client（方便链式调用）"""
    # 先执行分析
    with open(SAMPLE_ROUNDS, 'rb') as f_rounds, \
         open(SAMPLE_VITALS, 'rb') as f_vitals, \
         open(SAMPLE_SCHEDULES, 'rb') as f_schedules:

        data = {
            'rounds': (f_rounds, 'sample_rounds.csv'),
            'vitals': (f_vitals, 'sample_vitals.csv'),
            'schedules': (f_schedules, 'sample_schedules.csv'),
        }
        response = client.post('/api/analyze', data=data, content_type='multipart/form-data')

    assert response.status_code == 200, f"分析请求失败: {response.data}"
    result = response.get_json()
    assert result['success'] is True, f"分析未成功: {result}"
    assert result['total'] > 0, "分析结果应包含可疑案例"

    return client, result


class TestAPIAnalyze:
    """测试 POST /api/analyze 端点"""

    def test_analyze_success(self, client):
        """测试上传三个样例CSV，执行分析并返回200和案例列表"""
        with open(SAMPLE_ROUNDS, 'rb') as f_rounds, \
             open(SAMPLE_VITALS, 'rb') as f_vitals, \
             open(SAMPLE_SCHEDULES, 'rb') as f_schedules:

            data = {
                'rounds': (f_rounds, 'sample_rounds.csv'),
                'vitals': (f_vitals, 'sample_vitals.csv'),
                'schedules': (f_schedules, 'sample_schedules.csv'),
            }
            response = client.post('/api/analyze', data=data, content_type='multipart/form-data')

        assert response.status_code == 200, f"预期200，实际: {response.status_code}, {response.data}"

        result = response.get_json()
        assert result['success'] is True
        assert result['total'] > 0
        assert 'cases' in result
        assert isinstance(result['cases'], list)
        assert len(result['cases']) > 0
        assert 'summary' in result

    def test_analyze_missing_rounds_file(self, client):
        """测试缺少巡房记录文件"""
        with open(SAMPLE_VITALS, 'rb') as f_vitals, \
             open(SAMPLE_SCHEDULES, 'rb') as f_schedules:

            data = {
                'vitals': (f_vitals, 'sample_vitals.csv'),
                'schedules': (f_schedules, 'sample_schedules.csv'),
            }
            response = client.post('/api/analyze', data=data, content_type='multipart/form-data')

        assert response.status_code == 400
        result = response.get_json()
        assert 'error' in result
        assert 'rounds' in result['error'].lower() or '巡房' in result['error']

    def test_analyze_missing_vitals_file(self, client):
        """测试缺少体温单文件"""
        with open(SAMPLE_ROUNDS, 'rb') as f_rounds, \
             open(SAMPLE_SCHEDULES, 'rb') as f_schedules:

            data = {
                'rounds': (f_rounds, 'sample_rounds.csv'),
                'schedules': (f_schedules, 'sample_schedules.csv'),
            }
            response = client.post('/api/analyze', data=data, content_type='multipart/form-data')

        assert response.status_code == 400
        result = response.get_json()
        assert 'error' in result

    def test_analyze_missing_schedules_file(self, client):
        """测试缺少排班表文件"""
        with open(SAMPLE_ROUNDS, 'rb') as f_rounds, \
             open(SAMPLE_VITALS, 'rb') as f_vitals:

            data = {
                'rounds': (f_rounds, 'sample_rounds.csv'),
                'vitals': (f_vitals, 'sample_vitals.csv'),
            }
            response = client.post('/api/analyze', data=data, content_type='multipart/form-data')

        assert response.status_code == 400
        result = response.get_json()
        assert 'error' in result


class TestAPICases:
    """测试 GET /api/cases 端点"""

    def test_get_cases_after_analyze(self, analyze_and_get_cases):
        """测试获取案例列表（分析之后）"""
        client, analyze_result = analyze_and_get_cases

        response = client.get('/api/cases')
        assert response.status_code == 200, f"预期200，实际: {response.status_code}, {response.data}"

        result = response.get_json()
        assert 'cases' in result
        assert 'pagination' in result
        assert isinstance(result['cases'], list)
        assert result['pagination']['total'] > 0

    def test_filter_high_severity(self, analyze_and_get_cases):
        """测试 GET /api/cases?min_severity=HIGH 高危过滤"""
        client, analyze_result = analyze_and_get_cases

        # 获取高危案例
        response = client.get('/api/cases?min_severity=HIGH')
        assert response.status_code == 200, f"预期200，实际: {response.status_code}"

        result = response.get_json()
        assert 'cases' in result
        assert 'filters' in result
        assert result['filters']['min_severity'] == 'HIGH'

        # 验证所有返回的案例都是 HIGH severity
        high_count = analyze_result['summary']['by_severity'].get('HIGH', 0)
        for case in result['cases']:
            assert case['severity'] == 'HIGH', f"非 HIGH severity 案例混入: {case}"

        assert result['pagination']['total'] == high_count, f"高危数量不匹配: 期望{high_count}，实际{result['pagination']['total']}"

    def test_filter_case_type_time_conflict(self, analyze_and_get_cases):
        """测试 GET /api/cases?case_type=TIME_CONFLICT 类型过滤"""
        client, analyze_result = analyze_and_get_cases

        # 获取 TIME_CONFLICT 类型案例
        response = client.get('/api/cases?case_type=TIME_CONFLICT')
        assert response.status_code == 200, f"预期200，实际: {response.status_code}"

        result = response.get_json()
        assert 'cases' in result
        assert 'filters' in result

        # 验证所有返回的案例都是 TIME_CONFLICT 类型
        for case in result['cases']:
            assert case['case_type'] == 'TIME_CONFLICT', f"非 TIME_CONFLICT 案例混入: {case}"

    def test_filter_case_type_consecutive_absence(self, analyze_and_get_cases):
        """测试 GET /api/cases?case_type=CONSECUTIVE_ABSENCE 类型过滤"""
        client, analyze_result = analyze_and_get_cases

        response = client.get('/api/cases?case_type=CONSECUTIVE_ABSENCE')
        assert response.status_code == 200, f"预期200，实际: {response.status_code}"

        result = response.get_json()
        for case in result['cases']:
            assert case['case_type'] == 'CONSECUTIVE_ABSENCE'

    def test_filter_combined(self, analyze_and_get_cases):
        """测试组合过滤：HIGH severity + TIME_CONFLICT"""
        client, analyze_result = analyze_and_get_cases

        response = client.get('/api/cases?min_severity=HIGH&case_type=TIME_CONFLICT')
        assert response.status_code == 200

        result = response.get_json()
        for case in result['cases']:
            assert case['severity'] == 'HIGH'
            assert case['case_type'] == 'TIME_CONFLICT'

    def test_pagination(self, analyze_and_get_cases):
        """测试分页功能"""
        client, analyze_result = analyze_and_get_cases

        # 每页2条，获取第1页
        response = client.get('/api/cases?page=1&per_page=2')
        assert response.status_code == 200

        result = response.get_json()
        assert result['pagination']['page'] == 1
        assert result['pagination']['per_page'] == 2
        assert len(result['cases']) <= 2

    def test_get_cases_without_analyze(self, client):
        """测试没有先分析就获取案例（应返回404）"""
        response = client.get('/api/cases')
        assert response.status_code == 404
        result = response.get_json()
        assert 'error' in result


class TestAPISummary:
    """测试 GET /api/summary 端点"""

    def test_get_summary_after_analyze(self, analyze_and_get_cases):
        """测试获取统计汇总"""
        client, analyze_result = analyze_and_get_cases

        response = client.get('/api/summary')
        assert response.status_code == 200, f"预期200，实际: {response.status_code}, {response.data}"

        result = response.get_json()
        assert 'total' in result
        assert 'by_severity' in result
        assert 'by_type' in result
        assert 'by_type_and_severity' in result

        # 验证统计数据正确
        assert result['total'] == analyze_result['summary']['total']
        assert 'HIGH' in result['by_severity']
        assert 'MEDIUM' in result['by_severity']

    def test_get_summary_without_analyze(self, client):
        """测试没有先分析就获取汇总（应返回404）"""
        response = client.get('/api/summary')
        assert response.status_code == 404
        result = response.get_json()
        assert 'error' in result


class TestAPIConfig:
    """测试 GET/POST /api/config 端点"""

    def test_get_config(self, client):
        """测试获取当前配置"""
        response = client.get('/api/config')
        assert response.status_code == 200, f"预期200，实际: {response.status_code}"

        result = response.get_json()
        assert 'threshold_minutes' in result
        assert 'consecutive_days' in result
        assert 'cross_check_window_minutes' in result

    def test_post_update_config(self, client):
        """测试 POST /api/config 修改配置并验证生效"""
        # 获取原始配置
        response = client.get('/api/config')
        assert response.status_code == 200
        original_config = response.get_json()
        original_threshold = original_config.get('threshold_minutes', 5)

        # 修改配置
        new_threshold = 10
        response = client.post('/api/config',
                               json={'threshold_minutes': new_threshold},
                               content_type='application/json')
        assert response.status_code == 200, f"预期200，实际: {response.status_code}, {response.data}"

        result = response.get_json()
        assert result['success'] is True
        assert result['config']['threshold_minutes'] == new_threshold

        # 验证配置已更新（再次 GET）
        response = client.get('/api/config')
        assert response.status_code == 200
        updated_config = response.get_json()
        assert updated_config['threshold_minutes'] == new_threshold

    def test_post_invalid_config(self, client):
        """测试提交无效配置"""
        response = client.post('/api/config',
                               json={'threshold_minutes': -5},  # 无效值
                               content_type='application/json')
        # 应该返回 400 或其他错误
        assert response.status_code == 400

    def test_post_config_not_json(self, client):
        """测试不发送 JSON 格式"""
        response = client.post('/api/config',
                               data='threshold_minutes=10',
                               content_type='application/x-www-form-urlencoded')
        assert response.status_code == 400


class TestAPIHealth:
    """测试 GET /api/health 端点"""

    def test_health_check(self, client):
        """测试健康检查"""
        response = client.get('/api/health')
        assert response.status_code == 200

        result = response.get_json()
        assert result['status'] == 'ok'
        assert result['service'] == 'nursing-rounds-proxy-detector'
        assert 'version' in result
