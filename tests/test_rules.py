"""
规则1-4单元测试
覆盖正常数据、边界数据和已知可疑数据
"""

import pytest
from datetime import datetime, timedelta

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from src.models import (
    NursingRoundsRecord,
    VitalSignsRecord,
    NurseSchedule,
    ProxyFillerCase
)
from src.rules import (
    Rule1TimeConflict,
    Rule2ConsecutiveAbsence,
    Rule3VitalCrossCheck,
    Rule4ScheduleMismatch,
    detect_time_conflict,
    detect_consecutive_absence,
    detect_vital_cross_mismatch,
    detect_schedule_mismatch
)


class TestRule1TimeConflict:
    """Rule1 时间冲突检测 - 3个测试用例"""

    def test_normal_data_no_conflict(self):
        """正常数据测试：护士在不同时间巡房不同患者，无冲突"""
        records = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 10, 9, 0), 'day'),
            NursingRoundsRecord('P003', 'N001', datetime(2024, 1, 10, 10, 0), 'day'),
        ]
        rule = Rule1TimeConflict(threshold_minutes=5)
        cases = rule.detect(records)
        assert len(cases) == 0, "正常数据不应检测到冲突"

    def test_suspicious_data_conflict_detected(self):
        """可疑数据测试：护士在5分钟内巡房2个不同患者"""
        records = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 10, 8, 4), 'day'),  # 仅4分钟后
        ]
        rule = Rule1TimeConflict(threshold_minutes=5)
        cases = rule.detect(records)
        assert len(cases) == 1, "应检测到1个时间冲突"
        assert cases[0].case_type == 'TIME_CONFLICT'
        assert cases[0].severity == 'HIGH'
        assert 'P001' in cases[0].patient_id and 'P002' in cases[0].patient_id

    def test_boundary_exactly_5_minutes(self):
        """边界测试：恰好5分钟，应检测到冲突"""
        records = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 10, 8, 5), 'day'),  # 恰好5分钟后
        ]
        rule = Rule1TimeConflict(threshold_minutes=5)
        cases = rule.detect(records)
        assert len(cases) == 1, "恰好5分钟边界应检测到冲突"

    def test_boundary_just_over_5_minutes(self):
        """边界测试：超过5分钟（5分1秒），不应检测到冲突"""
        records = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 10, 8, 5, 1), 'day'),  # 超过5分钟1秒
        ]
        rule = Rule1TimeConflict(threshold_minutes=5)
        cases = rule.detect(records)
        assert len(cases) == 0, "超过5分钟不应检测到冲突"

    def test_same_patient_no_conflict(self):
        """同一患者多次巡房不应触发冲突"""
        records = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 3), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 5), 'day'),
        ]
        rule = Rule1TimeConflict(threshold_minutes=5)
        cases = rule.detect(records)
        assert len(cases) == 0, "同一患者多次巡房不应触发冲突"

    def test_empty_input(self):
        """空数据测试"""
        rule = Rule1TimeConflict(threshold_minutes=5)
        cases = rule.detect([])
        assert len(cases) == 0

    def test_convenience_function(self):
        """便捷函数测试"""
        records = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 10, 8, 3), 'day'),
        ]
        cases = detect_time_conflict(records, threshold_minutes=5)
        assert len(cases) == 1
        assert cases[0].case_type == 'TIME_CONFLICT'


class TestRule2ConsecutiveAbsence:
    """Rule2 连续未巡房检测 - 3个测试用例"""

    def test_normal_data_with_daily_rounds(self):
        """正常数据测试：患者每天都有巡房，无可疑"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 30), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 30), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 12, 8, 30), 'day'),
        ]
        vitals = [
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 0), 36.6, '118/78', 70),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 12, 8, 0), 36.4, '122/82', 74),
        ]
        rule = Rule2ConsecutiveAbsence(threshold_days=3)
        cases = rule.detect(rounds, vitals)
        assert len(cases) == 0, "正常数据不应检测到连续未巡房"

    def test_suspicious_consecutive_3_days_no_rounds(self):
        """可疑数据测试：连续3天有体温但无巡房"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            # 01-11, 01-12, 01-13 有体温但无巡房
        ]
        vitals = [
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '118/76', 70),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 0), 36.4, '120/78', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 12, 8, 0), 36.6, '122/80', 74),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 13, 8, 0), 36.5, '120/78', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 14, 8, 0), 36.4, '118/76', 70),
        ]
        rule = Rule2ConsecutiveAbsence(threshold_days=3)
        cases = rule.detect(rounds, vitals)
        # 应该有HIGH级别的连续未巡房告警
        high_cases = [c for c in cases if c.severity == 'HIGH']
        assert len(high_cases) >= 1, "应检测到连续3天未巡房"
        assert high_cases[0].case_type == 'CONSECUTIVE_ABSENCE'

    def test_frequency_below_average(self):
        """低于平均巡房频率检测"""
        # 创建多个患者的正常巡房记录以建立平均值
        rounds = [
            # P001: 5次巡房（高于平均）
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 0), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 12, 8, 0), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 13, 8, 0), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 14, 8, 0), 'day'),
            # P002: 只有1次巡房（低于平均值50%）
            NursingRoundsRecord('P002', 'N002', datetime(2024, 1, 10, 8, 0), 'day'),
        ]
        vitals = [
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 12, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 13, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 14, 8, 0), 36.5, '120/80', 72),
            # P002有5次体温但只有1次巡房
            VitalSignsRecord('P002', 'N002', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P002', 'N002', datetime(2024, 1, 11, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P002', 'N002', datetime(2024, 1, 12, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P002', 'N002', datetime(2024, 1, 13, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P002', 'N002', datetime(2024, 1, 14, 8, 0), 36.5, '120/80', 72),
        ]
        rule = Rule2ConsecutiveAbsence(threshold_days=3)
        cases = rule.detect(rounds, vitals)
        medium_cases = [c for c in cases if c.severity == 'MEDIUM']
        assert len(medium_cases) >= 1, "应检测到巡房频率显著低于平均值"

    def test_empty_vitals(self):
        """空体温数据测试"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        ]
        rule = Rule2ConsecutiveAbsence(threshold_days=3)
        cases = rule.detect(rounds, [])
        assert len(cases) == 0

    def test_patient_only_in_rounds(self):
        """只有巡房记录无体温记录的患者不应触发"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 0), 'day'),
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 12, 8, 0), 'day'),
        ]
        vitals = []  # 无体温记录
        rule = Rule2ConsecutiveAbsence(threshold_days=3)
        cases = rule.detect(rounds, vitals)
        assert len(cases) == 0

    def test_convenience_function(self):
        """便捷函数测试"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        ]
        vitals = [
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 12, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 13, 8, 0), 36.5, '120/80', 72),
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 14, 8, 0), 36.5, '120/80', 72),
        ]
        cases = detect_consecutive_absence(rounds, vitals, threshold_days=3)
        # 可能检测到HIGH或MEDIUM级别
        assert isinstance(cases, list)


class TestRule3VitalCrossCheck:
    """Rule3 体温-巡房交叉检测 - 3个测试用例"""

    def test_normal_same_nurse(self):
        """正常数据测试：同一护士填写体温和巡房记录"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 30), 'day'),
        ]
        vitals = [
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
        ]
        rule = Rule3VitalCrossCheck(cross_check_window_minutes=30)
        cases = rule.detect(rounds, vitals)
        assert len(cases) == 0, "同一护士不应触发"

    def test_suspicious_different_nurses_same_time(self):
        """可疑数据测试：护士不同但时间接近"""
        rounds = [
            NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 11, 8, 25), 'day'),
        ]
        vitals = [
            VitalSignsRecord('P002', 'N002', datetime(2024, 1, 11, 8, 30), 36.5, '120/80', 72),
        ]
        rule = Rule3VitalCrossCheck(cross_check_window_minutes=30)
        cases = rule.detect(rounds, vitals)
        assert len(cases) >= 1, "护士不同但时间接近应触发"
        assert cases[0].case_type == 'VITAL_CROSS_MISMATCH'
        assert cases[0].severity == 'MEDIUM'

    def test_time_not_overlapping(self):
        """正常数据测试：时间不重叠，护士不同但不接近"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        ]
        vitals = [
            VitalSignsRecord('P001', 'N002', datetime(2024, 1, 10, 10, 0), 36.5, '120/80', 72),  # 2小时后
        ]
        rule = Rule3VitalCrossCheck(cross_check_window_minutes=30)
        cases = rule.detect(rounds, vitals)
        assert len(cases) == 0, "时间不接近不应触发"

    def test_with_schedule_mismatch(self):
        """结合排班表测试：体温护士在岗但巡房护士不在岗"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 25), 'day'),
        ]
        vitals = [
            VitalSignsRecord('P001', 'N002', datetime(2024, 1, 10, 8, 30), 36.5, '120/80', 72),
        ]
        schedules = [
            NurseSchedule('N002', '2024-01-10', 'day'),  # N002在岗，N001不在岗
        ]
        rule = Rule3VitalCrossCheck(cross_check_window_minutes=30)
        cases = rule.detect(rounds, vitals, schedules)
        assert len(cases) >= 1, "排班不符应触发"
        assert 'N002' in cases[0].description, "描述应包含排班判断"

    def test_empty_rounds(self):
        """空巡房记录测试"""
        vitals = [
            VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
        ]
        rule = Rule3VitalCrossCheck(cross_check_window_minutes=30)
        cases = rule.detect([], vitals)
        assert len(cases) == 0

    def test_empty_vitals(self):
        """空体温记录测试"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        ]
        rule = Rule3VitalCrossCheck(cross_check_window_minutes=30)
        cases = rule.detect(rounds, [])
        assert len(cases) == 0

    def test_convenience_function(self):
        """便捷函数测试"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 25), 'day'),
        ]
        vitals = [
            VitalSignsRecord('P001', 'N002', datetime(2024, 1, 10, 8, 30), 36.5, '120/80', 72),
        ]
        cases = detect_vital_cross_mismatch(rounds, vitals, cross_check_window_minutes=30)
        assert len(cases) >= 1
        assert cases[0].case_type == 'VITAL_CROSS_MISMATCH'


class TestRule4ScheduleMismatch:
    """Rule4 排班不符检测 - 3个测试用例"""

    def test_normal_matching_schedule(self):
        """正常数据测试：护士在岗且时段匹配"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
            NursingRoundsRecord('P001', 'N002', datetime(2024, 1, 10, 20, 0), 'night'),
        ]
        schedules = [
            NurseSchedule('N001', '2024-01-10', 'day'),
            NurseSchedule('N002', '2024-01-10', 'night'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect(rounds, schedules)
        assert len(cases) == 0, "排班匹配不应触发"

    def test_suspicious_no_schedule_record(self):
        """可疑数据测试1：护士当日无排班记录但有巡房"""
        rounds = [
            NursingRoundsRecord('P002', 'N004', datetime(2024, 1, 11, 8, 0), 'day'),
        ]
        schedules = [
            NurseSchedule('N001', '2024-01-11', 'day'),
            NurseSchedule('N002', '2024-01-11', 'day'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect(rounds, schedules)
        assert len(cases) == 1, "应检测到无排班记录"
        assert cases[0].case_type == 'SCHEDULE_MISMATCH'
        assert cases[0].severity == 'HIGH'

    def test_suspicious_day_shift_night_time(self):
        """可疑数据测试2：白班护士在夜班时段(23:00-06:00)巡房"""
        rounds = [
            NursingRoundsRecord('P003', 'N001', datetime(2024, 1, 12, 23, 30), 'night'),
        ]
        schedules = [
            NurseSchedule('N001', '2024-01-12', 'day'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect(rounds, schedules)
        assert len(cases) == 1, "应检测到白班护士夜班时段巡房"
        assert cases[0].case_type == 'SCHEDULE_MISMATCH'
        assert cases[0].severity == 'MEDIUM'

    def test_boundary_hour_23(self):
        """边界测试：23:00属于夜班时段"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 23, 0), 'night'),
        ]
        schedules = [
            NurseSchedule('N001', '2024-01-10', 'day'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect(rounds, schedules)
        assert len(cases) == 1
        assert cases[0].severity == 'MEDIUM'

    def test_boundary_hour_22(self):
        """边界测试：22:59不属于夜班时段（23:00才是）"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 22, 59), 'day'),
        ]
        schedules = [
            NurseSchedule('N001', '2024-01-10', 'day'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect(rounds, schedules)
        assert len(cases) == 0, "22:59不应被判定为夜班时段"

    def test_boundary_hour_6(self):
        """边界测试：05:59属于夜班时段（23:00-06:00，06:00前都算）"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 5, 59), 'night'),
        ]
        schedules = [
            NurseSchedule('N001', '2024-01-10', 'day'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect(rounds, schedules)
        assert len(cases) == 1, "05:59属于夜班时段(23:00-06:00)"

    def test_boundary_hour_6_exactly(self):
        """边界测试：06:00开始属于夜班时段结束"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 6, 0), 'day'),
        ]
        schedules = [
            NurseSchedule('N001', '2024-01-10', 'day'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect(rounds, schedules)
        assert len(cases) == 0, "06:00不算夜班时段"

    def test_night_shift_at_night_time(self):
        """夜班护士在夜班时段巡房应为正常"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 23, 30), 'night'),
        ]
        schedules = [
            NurseSchedule('N001', '2024-01-10', 'night'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect(rounds, schedules)
        assert len(cases) == 0, "夜班护士夜班时段巡房应为正常"

    def test_empty_rounds(self):
        """空巡房记录测试"""
        schedules = [
            NurseSchedule('N001', '2024-01-10', 'day'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect([], schedules)
        assert len(cases) == 0

    def test_empty_schedules(self):
        """空排班表测试：无排班表则所有记录都应标记为HIGH"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        ]
        rule = Rule4ScheduleMismatch()
        cases = rule.detect(rounds, [])
        assert len(cases) == 1
        assert cases[0].severity == 'HIGH'

    def test_convenience_function(self):
        """便捷函数测试"""
        rounds = [
            NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 0), 'day'),
        ]
        schedules = [
            NurseSchedule('N001', '2024-01-11', 'day'),
        ]
        cases = detect_schedule_mismatch(rounds, schedules)
        assert len(cases) == 0


if __name__ == '__main__':
    pytest.main([__file__, '-v'])