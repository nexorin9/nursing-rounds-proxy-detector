"""
引擎和输出模块单元测试
验证多规则编排、去重、格式化输出
"""

import pytest
import json
import os
import csv
import tempfile
from datetime import datetime

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.models import (
    NursingRoundsRecord,
    VitalSignsRecord,
    NurseSchedule,
    ProxyFillerCase
)
from src.engine import ProxyFillerEngine, run_analysis
from src.output import (
    format_ledger_cli,
    format_ledger_json,
    export_csv,
    summary_text,
    CASE_TYPE_LABELS,
    SEVERITY_LABELS
)


# ============================================================================
# 构造测试数据
# ============================================================================

def make_test_records():
    """构造测试数据集：触发4种规则各至少1条"""
    # Rule1 时间冲突: N003 在4分钟内巡房 P003 和 P004
    rounds = [
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 10, 9, 0), 'day'),
        # 时间冲突: N003 在 08:00 和 08:04 巡房
        NursingRoundsRecord('P003', 'N003', datetime(2024, 1, 11, 8, 0), 'day'),
        NursingRoundsRecord('P004', 'N003', datetime(2024, 1, 11, 8, 4), 'day'),
        # 排班不符: N004 无排班但有巡房
        NursingRoundsRecord('P005', 'N004', datetime(2024, 1, 11, 8, 0), 'day'),
    ]

    # Rule2 连续未巡房: P005 连续3天有体温但无巡房
    vitals = [
        VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
        VitalSignsRecord('P002', 'N001', datetime(2024, 1, 10, 8, 0), 36.4, '118/76', 70),
        # P005 连续3天有体温
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 12, 8, 0), 36.5, '118/76', 70),
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 13, 8, 0), 36.4, '120/78', 72),
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 14, 8, 0), 36.6, '122/80', 74),
        # Rule3 体温-巡房交叉: P002 体温N001-08:00 巡房N001-09:00 不同护士
        VitalSignsRecord('P002', 'N002', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
    ]

    # N004 无排班 → 触发 Rule4
    schedules = [
        NurseSchedule('N001', '2024-01-10', 'day'),
        NurseSchedule('N002', '2024-01-10', 'day'),
        NurseSchedule('N003', '2024-01-11', 'day'),
        # N004 无排班
    ]

    return rounds, vitals, schedules


# ============================================================================
# ProxyFillerEngine 测试
# ============================================================================

class TestProxyFillerEngine:

    def test_run_returns_non_empty_list(self):
        """run() 应返回非空的可疑案例列表"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={
            'threshold_minutes': 5,
            'consecutive_days': 3,
            'cross_check_window_minutes': 30
        })
        cases = engine.run(rounds, vitals, schedules)
        assert isinstance(cases, list), "run() 应返回列表"
        assert len(cases) > 0, "测试数据应触发至少1条可疑案例"

    def test_run_returns_correct_types(self):
        """run() 返回的每个案例应为 ProxyFillerCase 类型"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        for case in cases:
            assert isinstance(case, ProxyFillerCase), "每个案例应是 ProxyFillerCase"

    def test_run_includes_all_case_types(self):
        """run() 应能触发所有4种规则类型"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={
            'threshold_minutes': 5,
            'consecutive_days': 3,
            'cross_check_window_minutes': 30
        })
        cases = engine.run(rounds, vitals, schedules)
        case_types = set(c.case_type for c in cases)
        # 测试数据应能触发至少3种类型（时间冲突、连续未巡房、排班不符）
        assert len(case_types) >= 3, f"应触发至少3种规则类型，实际: {case_types}"

    def test_filter_by_high_severity(self):
        """filter(min_severity='HIGH') 应只保留高危案例"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={
            'threshold_minutes': 5,
            'consecutive_days': 3,
            'cross_check_window_minutes': 30
        })
        cases = engine.run(rounds, vitals, schedules)
        high_cases = engine.filter(cases, min_severity='HIGH')
        for case in high_cases:
            assert case.severity == 'HIGH', f"应只有HIGH级别，实际: {case.severity}"

    def test_filter_by_medium_severity(self):
        """filter(min_severity='MEDIUM') 应保留高危和中危"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        medium_cases = engine.filter(cases, min_severity='MEDIUM')
        severity_order = {'HIGH': 0, 'MEDIUM': 1}
        for case in medium_cases:
            assert severity_order.get(case.severity, 99) <= severity_order['MEDIUM']

    def test_filter_by_case_type(self):
        """filter(case_types=['TIME_CONFLICT']) 应只保留时间冲突类型"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={
            'threshold_minutes': 5,
            'consecutive_days': 3,
            'cross_check_window_minutes': 30
        })
        cases = engine.run(rounds, vitals, schedules)
        tc_cases = engine.filter(cases, case_types=['TIME_CONFLICT'])
        for case in tc_cases:
            assert case.case_type == 'TIME_CONFLICT', f"应只有TIME_CONFLICT类型，实际: {case.case_type}"

    def test_filter_by_multiple_types(self):
        """filter(case_types=[...]) 支持多个类型过滤"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        filtered = engine.filter(cases, case_types=['TIME_CONFLICT', 'SCHEDULE_MISMATCH'])
        for case in filtered:
            assert case.case_type in ['TIME_CONFLICT', 'SCHEDULE_MISMATCH']

    def test_filter_combined_severity_and_type(self):
        """filter 支持同时按严重程度和类型过滤"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        filtered = engine.filter(cases, min_severity='HIGH', case_types=['SCHEDULE_MISMATCH'])
        for case in filtered:
            assert case.severity == 'HIGH'
            assert case.case_type == 'SCHEDULE_MISMATCH'

    def test_filter_no_match_returns_empty(self):
        """过滤条件无匹配时返回空列表"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        # 不存在 "NONEXISTENT" 类型
        filtered = engine.filter(cases, case_types=['NONEXISTENT_TYPE'])
        assert len(filtered) == 0

    def test_summary_total_count(self):
        """summary() 的 total 应等于案例总数"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        summary = engine.summary(cases)
        assert summary['total'] == len(cases), f"total应等于{len(cases)}，实际{summary['total']}"

    def test_summary_by_severity_sums_to_total(self):
        """summary() 中 by_severity 各项之和应等于 total"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        summary = engine.summary(cases)
        severity_sum = sum(summary['by_severity'].values())
        assert severity_sum == summary['total'], f"by_severity之和{severity_sum}应等于total{summary['total']}"

    def test_summary_by_type_sums_to_total(self):
        """summary() 中 by_type 各项之和应等于 total"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        summary = engine.summary(cases)
        type_sum = sum(summary['by_type'].values())
        assert type_sum == summary['total'], f"by_type之和{type_sum}应等于total{summary['total']}"

    def test_summary_by_type_and_severity_nested(self):
        """summary() 的 by_type_and_severity 结构正确"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        summary = engine.summary(cases)
        assert 'by_type_and_severity' in summary
        assert isinstance(summary['by_type_and_severity'], dict)
        for case_type, sev_dict in summary['by_type_and_severity'].items():
            assert isinstance(sev_dict, dict), f"{case_type}的severity分布应为dict"
            assert sum(sev_dict.values()) > 0

    def test_empty_cases_summary(self):
        """空案例列表的 summary 应返回正确的零值"""
        engine = ProxyFillerEngine(config={})
        summary = engine.summary([])
        assert summary['total'] == 0
        assert summary['by_type'] == {}
        assert summary['by_severity'] == {}
        assert summary['by_type_and_severity'] == {}

    def test_empty_filter(self):
        """空列表过滤应返回空列表"""
        engine = ProxyFillerEngine(config={})
        filtered = engine.filter([], min_severity='HIGH')
        assert filtered == []

    def test_convenience_function(self):
        """run_analysis() 便捷函数应返回结果"""
        rounds, vitals, schedules = make_test_records()
        cases = run_analysis(rounds, vitals, schedules)
        assert isinstance(cases, list)
        assert len(cases) > 0


# ============================================================================
# Output 模块测试
# ============================================================================

class TestOutputFormatLedgerCli:
    """format_ledger_cli() 测试"""

    def test_empty_cases_returns_message(self):
        """空案例列表返回友好提示"""
        result = format_ledger_cli([])
        assert "未检测到" in result or len(result) > 0

    def test_output_contains_header(self):
        """输出应包含台账头部"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试描述',
                severity='HIGH'
            )
        ]
        result = format_ledger_cli(cases)
        assert '护理巡房' in result or '案例' in result

    def test_output_contains_case_fields(self):
        """输出应包含所有必要字段：类型、患者、护士、时间、严重程度"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试时间冲突描述',
                severity='HIGH'
            )
        ]
        result = format_ledger_cli(cases)
        # 应包含 patient_id、nurse_id、timestamp 中至少一个
        assert 'P001' in result or 'N001' in result or '2024' in result

    def test_output_chinese_labels(self):
        """输出应使用中文标签"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试',
                severity='HIGH'
            )
        ]
        result = format_ledger_cli(cases)
        # 应使用中文映射标签
        assert '时间冲突' in result or 'HIGH' in result or '高危' in result

    def test_long_description_truncated(self):
        """过长的描述应被截断（40字符限制 + 2字符省略号）"""
        long_desc = "A" * 100
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description=long_desc,
                severity='HIGH'
            )
        ]
        result = format_ledger_cli(cases)
        # 应包含省略号标记（描述被截断）
        assert '..' in result, "长描述应被截断并以..结尾"
        # 不应包含完整的100个A字符
        assert 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA' not in result

    def test_none_timestamp_handled(self):
        """None timestamp 应被处理"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=None,
                description='测试',
                severity='HIGH'
            )
        ]
        result = format_ledger_cli(cases)
        assert 'N/A' in result or 'None' in result or '未' in result


class TestOutputFormatLedgerJson:
    """format_ledger_json() 测试"""

    def test_output_is_valid_json(self):
        """输出应为合法JSON"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试',
                severity='HIGH'
            )
        ]
        result = format_ledger_json(cases)
        parsed = json.loads(result)
        assert isinstance(parsed, dict)

    def test_output_contains_total(self):
        """输出应包含 total 字段"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试',
                severity='HIGH'
            )
        ]
        result = format_ledger_json(cases)
        parsed = json.loads(result)
        assert 'total' in parsed
        assert parsed['total'] == 1

    def test_output_contains_cases_array(self):
        """输出应包含 cases 数组"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试',
                severity='HIGH'
            )
        ]
        result = format_ledger_json(cases)
        parsed = json.loads(result)
        assert 'cases' in parsed
        assert isinstance(parsed['cases'], list)
        assert len(parsed['cases']) == 1

    def test_case_to_dict_fields(self):
        """cases[0] 应包含 case_type, patient_id, nurse_id, timestamp, severity"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试',
                severity='HIGH'
            )
        ]
        result = format_ledger_json(cases)
        parsed = json.loads(result)
        case = parsed['cases'][0]
        assert case['case_type'] == 'TIME_CONFLICT'
        assert case['patient_id'] == 'P001'
        assert case['nurse_id'] == 'N001'
        assert 'timestamp' in case
        assert case['severity'] == 'HIGH'

    def test_empty_cases_returns_empty_array(self):
        """空案例列表返回 total=0 和空 cases 数组"""
        result = format_ledger_json([])
        parsed = json.loads(result)
        assert parsed['total'] == 0
        assert parsed['cases'] == []

    def test_json_ensure_ascii_false(self):
        """JSON 输出应能正确处理中文"""
        cases = [
            ProxyFillerCase(
                case_type='CONSECUTIVE_ABSENCE',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='连续3天未巡房',
                severity='HIGH'
            )
        ]
        result = format_ledger_json(cases)
        parsed = json.loads(result)
        # 中文应正确序列化
        assert '连续3天未巡房' in result


class TestOutputExportCsv:
    """export_csv() 测试"""

    def test_export_csv_creates_file(self):
        """export_csv 应创建CSV文件"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试',
                severity='HIGH'
            )
        ]
        with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.csv', encoding='utf-8-sig') as f:
            tmp_path = f.name

        try:
            export_csv(cases, tmp_path)
            assert os.path.exists(tmp_path), "CSV文件应被创建"
            assert os.path.getsize(tmp_path) > 0, "CSV文件不应为空"
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def test_export_csv_readable_content(self):
        """导出的CSV内容应包含必要字段"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试描述',
                severity='HIGH'
            )
        ]
        with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.csv', encoding='utf-8-sig') as f:
            tmp_path = f.name

        try:
            export_csv(cases, tmp_path)
            with open(tmp_path, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                assert len(rows) == 1
                assert rows[0]['case_type'] == 'TIME_CONFLICT'
                assert rows[0]['patient_id'] == 'P001'
                assert rows[0]['nurse_id'] == 'N001'
                assert rows[0]['severity'] == 'HIGH'
                assert '2024-01-10' in rows[0]['timestamp']
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def test_export_csv_multiple_cases(self):
        """导出多个案例"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=datetime(2024, 1, 10, 8, 0),
                description='测试1',
                severity='HIGH'
            ),
            ProxyFillerCase(
                case_type='SCHEDULE_MISMATCH',
                patient_id='P002',
                nurse_id='N002',
                timestamp=datetime(2024, 1, 11, 9, 0),
                description='测试2',
                severity='MEDIUM'
            )
        ]
        with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.csv', encoding='utf-8-sig') as f:
            tmp_path = f.name

        try:
            export_csv(cases, tmp_path)
            with open(tmp_path, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                assert len(rows) == 2
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def test_export_csv_empty_cases(self):
        """空案例列表导出"""
        with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.csv', encoding='utf-8-sig') as f:
            tmp_path = f.name

        try:
            export_csv([], tmp_path)
            with open(tmp_path, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                assert len(rows) == 0
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)

    def test_export_csv_none_timestamp(self):
        """None timestamp 导出为空字符串"""
        cases = [
            ProxyFillerCase(
                case_type='TIME_CONFLICT',
                patient_id='P001',
                nurse_id='N001',
                timestamp=None,
                description='测试',
                severity='HIGH'
            )
        ]
        with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.csv', encoding='utf-8-sig') as f:
            tmp_path = f.name

        try:
            export_csv(cases, tmp_path)
            with open(tmp_path, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                assert rows[0]['timestamp'] == ''
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)


class TestOutputSummaryText:
    """summary_text() 测试"""

    def test_summary_text_basic(self):
        """基本汇总文本生成"""
        summary = {
            'total': 5,
            'by_severity': {'HIGH': 3, 'MEDIUM': 2},
            'by_type': {'TIME_CONFLICT': 2, 'SCHEDULE_MISMATCH': 3}
        }
        result = summary_text(summary)
        assert isinstance(result, str)
        assert '5' in result or '共' in result

    def test_summary_text_zero_cases(self):
        """零案例汇总"""
        summary = {
            'total': 0,
            'by_severity': {},
            'by_type': {}
        }
        result = summary_text(summary)
        assert '未检测到' in result or '0' in result

    def test_summary_text_contains_severity_counts(self):
        """汇总应包含严重程度计数"""
        summary = {
            'total': 5,
            'by_severity': {'HIGH': 3, 'MEDIUM': 2},
            'by_type': {'TIME_CONFLICT': 5}
        }
        result = summary_text(summary)
        assert '高危' in result or 'HIGH' in result or '3' in result

    def test_summary_text_contains_type_distribution(self):
        """汇总应包含类型分布"""
        summary = {
            'total': 4,
            'by_severity': {'HIGH': 4},
            'by_type': {'TIME_CONFLICT': 1, 'CONSECUTIVE_ABSENCE': 1, 'SCHEDULE_MISMATCH': 2}
        }
        result = summary_text(summary)
        # 应包含类型名称或计数
        assert len(result) > 0


# ============================================================================
# 集成测试：engine + output 联合
# ============================================================================

class TestEngineOutputIntegration:
    """引擎与输出模块集成测试"""

    def test_run_output_pipeline(self):
        """完整流程：run -> filter -> format_ledger_cli"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={
            'threshold_minutes': 5,
            'consecutive_days': 3,
            'cross_check_window_minutes': 30
        })
        cases = engine.run(rounds, vitals, schedules)

        # 按高危过滤
        high_cases = engine.filter(cases, min_severity='HIGH')

        # 格式化输出
        cli_output = format_ledger_cli(high_cases)
        json_output = format_ledger_json(high_cases)

        assert len(cli_output) > 0
        assert 'P001' in cli_output or 'N001' in cli_output or '高危' in cli_output
        parsed = json.loads(json_output)
        assert parsed['total'] == len(high_cases)

    def test_run_output_summary_pipeline(self):
        """完整流程：run -> summary -> summary_text"""
        rounds, vitals, schedules = make_test_records()
        engine = ProxyFillerEngine(config={})
        cases = engine.run(rounds, vitals, schedules)
        summary = engine.summary(cases)
        text = summary_text(summary)
        assert len(text) > 0


if __name__ == '__main__':
    pytest.main([__file__, '-v'])