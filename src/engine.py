"""
规则编排引擎 - 护理巡房代填检测器
依次运行4条规则，合并去重，支持过滤和统计
"""

import logging
from typing import List, Dict, Optional, Tuple
from collections import defaultdict

# 配置日志记录器
logger = logging.getLogger(__name__)

from .models import (
    NursingRoundsRecord,
    VitalSignsRecord,
    NurseSchedule,
    ProxyFillerCase,
    DataBundle
)
from .rules import (
    Rule1TimeConflict,
    Rule2ConsecutiveAbsence,
    Rule3VitalCrossCheck,
    Rule4ScheduleMismatch,
)


class ProxyFillerEngine:
    """
    规则编排引擎

    依次运行4条规则，合并去重（同一 patient_id+nurse_id+timestamp 合并为1条，取最高severity），
    支持按严重程度和类型过滤，提供统计汇总功能
    """

    def __init__(self, config: Optional[Dict] = None):
        """
        初始化引擎

        Args:
            config: 配置字典，包含各规则的阈值参数
                   - threshold_minutes: 时间冲突阈值（默认5分钟）
                   - consecutive_days: 连续未巡房天数阈值（默认3天）
                   - cross_check_window_minutes: 体温-巡房交叉检测时间窗口（默认30分钟）
        """
        self.config = config or {}
        self.threshold_minutes = self.config.get('threshold_minutes', 5)
        self.consecutive_days = self.config.get('consecutive_days', 3)
        self.cross_check_window_minutes = self.config.get('cross_check_window_minutes', 30)

        # 初始化各规则
        self.rule1 = Rule1TimeConflict(threshold_minutes=self.threshold_minutes)
        self.rule2 = Rule2ConsecutiveAbsence(threshold_days=self.consecutive_days)
        self.rule3 = Rule3VitalCrossCheck(cross_check_window_minutes=self.cross_check_window_minutes)
        self.rule4 = Rule4ScheduleMismatch()

    def run(
        self,
        rounds: List[NursingRoundsRecord],
        vitals: List[VitalSignsRecord],
        schedules: List[NurseSchedule]
    ) -> List[ProxyFillerCase]:
        """
        运行所有规则，返回合并去重后的可疑案例列表

        Args:
            rounds: 巡房记录列表
            vitals: 体温单记录列表
            schedules: 排班表列表

        Returns:
            合并去重后的 ProxyFillerCase 列表
        """
        all_cases: List[ProxyFillerCase] = []

        # Rule1: 时间冲突检测
        logger.info(f"开始执行 Rule1 时间冲突检测，巡房记录: {len(rounds)} 条")
        cases1 = self.rule1.detect(rounds)
        logger.info(f"Rule1 检测完成，检测到 {len(cases1)} 条可疑案例")
        all_cases.extend(cases1)

        # Rule2: 连续未巡房检测
        logger.info(f"开始执行 Rule2 连续未巡房检测")
        cases2 = self.rule2.detect(rounds, vitals)
        logger.info(f"Rule2 检测完成，检测到 {len(cases2)} 条可疑案例")
        all_cases.extend(cases2)

        # Rule3: 体温-巡房交叉检测
        logger.info(f"开始执行 Rule3 体温-巡房交叉检测")
        cases3 = self.rule3.detect(rounds, vitals, schedules)
        logger.info(f"Rule3 检测完成，检测到 {len(cases3)} 条可疑案例")
        all_cases.extend(cases3)

        # Rule4: 排班不符检测
        logger.info(f"开始执行 Rule4 排班不符检测")
        cases4 = self.rule4.detect(rounds, schedules)
        logger.info(f"Rule4 检测完成，检测到 {len(cases4)} 条可疑案例")
        all_cases.extend(cases4)

        # 合并去重
        logger.debug(f"开始合并去重，原始案例总数: {len(all_cases)}")
        merged_cases = self._merge_cases(all_cases)
        logger.info(f"合并去重完成，最终可疑案例总数: {len(merged_cases)}")

        return merged_cases

    def _merge_cases(self, cases: List[ProxyFillerCase]) -> List[ProxyFillerCase]:
        """
        合并去重：同一 patient_id+nurse_id+timestamp 合并为1条，取最高severity

        Args:
            cases: 所有可疑案例列表

        Returns:
            合并去重后的案例列表
        """
        # 按 (patient_id, nurse_id, timestamp, case_type) 分组
        # 注意：不同 case_type 需要保留，因为它们代表不同类型的违规
        grouped: Dict[Tuple[str, str, str, str], List[ProxyFillerCase]] = defaultdict(list)

        for case in cases:
            key = self._case_key(case)
            grouped[key].append(case)

        merged: List[ProxyFillerCase] = []

        for key, case_list in grouped.items():
            if len(case_list) == 1:
                merged.append(case_list[0])
            else:
                # 多个案例，取最高severity
                # severity排序: HIGH > MEDIUM
                severity_order = {'HIGH': 0, 'MEDIUM': 1}
                sorted_cases = sorted(
                    case_list,
                    key=lambda c: severity_order.get(c.severity, 99)
                )
                # 取severity最高的（排在最前面）
                merged.append(sorted_cases[0])

        # 按 timestamp 降序排序（最新的在前）
        merged.sort(key=lambda c: c.timestamp if c.timestamp else '', reverse=True)

        return merged

    def _case_key(self, case: ProxyFillerCase) -> Tuple[str, str, str, str]:
        """
        生成案例唯一标识键

        Args:
            case: 可疑案例

        Returns:
            (patient_id, nurse_id, timestamp_str, case_type) 元组
        """
        ts_str = case.timestamp.strftime('%Y-%m-%d %H:%M:%S') if case.timestamp else ''
        return (case.patient_id, case.nurse_id, ts_str, case.case_type)

    def filter(
        self,
        cases: List[ProxyFillerCase],
        min_severity: Optional[str] = None,
        case_types: Optional[List[str]] = None
    ) -> List[ProxyFillerCase]:
        """
        按严重程度和类型过滤案例

        Args:
            cases: 可疑案例列表
            min_severity: 最低严重程度 ('HIGH' 或 'MEDIUM')
            case_types: 要保留的案例类型列表

        Returns:
            过滤后的案例列表
        """
        filtered = cases

        # 按严重程度过滤
        if min_severity:
            severity_order = {'HIGH': 0, 'MEDIUM': 1}
            min_level = severity_order.get(min_severity.upper(), 99)

            def meets_severity(case: ProxyFillerCase) -> bool:
                case_level = severity_order.get(case.severity.upper(), 99)
                return case_level <= min_level

            filtered = [c for c in filtered if meets_severity(c)]

        # 按类型过滤
        if case_types:
            case_types_upper = [ct.upper() for ct in case_types]
            filtered = [c for c in filtered if c.case_type.upper() in case_types_upper]

        return filtered

    def summary(self, cases: List[ProxyFillerCase]) -> Dict:
        """
        统计汇总：各类别计数、严重程度分布

        Args:
            cases: 可疑案例列表

        Returns:
            包含统计信息的字典
        """
        total = len(cases)

        # 按类型统计
        by_type: Dict[str, int] = defaultdict(int)
        for case in cases:
            by_type[case.case_type] += 1

        # 按严重程度统计
        by_severity: Dict[str, int] = defaultdict(int)
        for case in cases:
            by_severity[case.severity] += 1

        # 各类别的严重程度分布
        by_type_and_severity: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for case in cases:
            by_type_and_severity[case.case_type][case.severity] += 1

        return {
            'total': total,
            'by_type': dict(by_type),
            'by_severity': dict(by_severity),
            'by_type_and_severity': {k: dict(v) for k, v in by_type_and_severity.items()}
        }


def run_analysis(
    rounds: List[NursingRoundsRecord],
    vitals: List[VitalSignsRecord],
    schedules: List[NurseSchedule],
    config: Optional[Dict] = None
) -> List[ProxyFillerCase]:
    """
    便捷函数：运行完整分析

    Args:
        rounds: 巡房记录列表
        vitals: 体温单记录列表
        schedules: 排班表列表
        config: 配置字典

    Returns:
        可疑案例列表
    """
    engine = ProxyFillerEngine(config=config)
    return engine.run(rounds, vitals, schedules)


if __name__ == '__main__':
    # Dry-run 测试
    from datetime import datetime

    print("=== 规则编排引擎 Dry-run 测试 ===\n")

    # 构造测试数据
    test_rounds = [
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 9, 0), 'day'),
        NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 10, 10, 0), 'day'),
        # 可疑数据：N003 在4分钟内巡房 P003 和 P004
        NursingRoundsRecord('P003', 'N003', datetime(2024, 1, 11, 8, 0), 'day'),
        NursingRoundsRecord('P004', 'N003', datetime(2024, 1, 11, 8, 4), 'day'),
        # 可疑数据：N004 无排班但有巡房
        NursingRoundsRecord('P005', 'N004', datetime(2024, 1, 11, 8, 0), 'day'),
    ]

    test_vitals = [
        VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
        VitalSignsRecord('P002', 'N001', datetime(2024, 1, 10, 8, 0), 36.4, '118/76', 70),
        # 可疑数据：P005 连续3天有体温但无巡房
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 12, 8, 0), 36.5, '118/76', 70),
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 13, 8, 0), 36.4, '120/78', 72),
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 14, 8, 0), 36.6, '122/80', 74),
    ]

    test_schedules = [
        NurseSchedule('N001', '2024-01-10', 'day'),
        NurseSchedule('N002', '2024-01-10', 'day'),
        NurseSchedule('N003', '2024-01-11', 'day'),
        # N004 无排班
    ]

    # 创建引擎
    config = {
        'threshold_minutes': 5,
        'consecutive_days': 3,
        'cross_check_window_minutes': 30
    }
    engine = ProxyFillerEngine(config=config)

    print(f"加载数据: 巡房记录 {len(test_rounds)} 条, 体温记录 {len(test_vitals)} 条, 排班记录 {len(test_schedules)} 条")
    print()

    # 运行分析
    all_cases = engine.run(test_rounds, test_vitals, test_schedules)
    print(f"检测到可疑案例 {len(all_cases)} 条\n")

    # 统计汇总
    summary = engine.summary(all_cases)
    print("=== 统计汇总 ===")
    print(f"总计: {summary['total']} 条可疑案例")
    print(f"按严重程度: {summary['by_severity']}")
    print(f"按类型: {summary['by_type']}")
    print()

    # 过滤测试
    print("=== 过滤测试 ===")
    high_cases = engine.filter(all_cases, min_severity='HIGH')
    print(f"高危案例: {len(high_cases)} 条")
    for case in high_cases:
        print(f"  - {case.case_type} | {case.patient_id} | {case.nurse_id} | severity={case.severity}")

    print()
    time_conflict_cases = engine.filter(all_cases, case_types=['TIME_CONFLICT'])
    print(f"时间冲突类型案例: {len(time_conflict_cases)} 条")

    print("\n=== 测试完成 ===")