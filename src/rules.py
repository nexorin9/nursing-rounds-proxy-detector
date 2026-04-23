"""
规则引擎 - 检测护理巡房代填可疑模式
包含4条核心规则
"""

from datetime import timedelta
from typing import List, Dict, Tuple
from collections import defaultdict

from .models import NursingRoundsRecord, VitalSignsRecord, NurseSchedule, ProxyFillerCase


class Rule1TimeConflict:
    """
    规则1：时间冲突检测

    检测同一护士在短时间（如5分钟）内出现多个不同患者巡房记录
    物理上不可能完成的情况，判定为代填嫌疑

    严重程度：HIGH
    """

    def __init__(self, threshold_minutes: int = 5):
        self.threshold_minutes = threshold_minutes

    def detect(self, rounds: List[NursingRoundsRecord]) -> List[ProxyFillerCase]:
        """
        检测时间冲突

        Args:
            rounds: 巡房记录列表
            threshold_minutes: 阈值（默认5分钟）

        Returns:
            ProxyFillerCase列表，case_type='TIME_CONFLICT', severity='HIGH'
        """
        if not rounds:
            return []

        # 按护士ID分组
        nurse_groups: Dict[str, List[NursingRoundsRecord]] = defaultdict(list)
        for record in rounds:
            nurse_groups[record.nurse_id].append(record)

        cases: List[ProxyFillerCase] = []

        for nurse_id, records in nurse_groups.items():
            if len(records) < 2:
                continue

            # 按时间排序
            sorted_records = sorted(records, key=lambda r: r.timestamp)

            # 滑动窗口检测：在threshold时间内访问多个不同患者
            for i in range(len(sorted_records)):
                current_record = sorted_records[i]
                conflicting_records: List[NursingRoundsRecord] = [current_record]

                # 查找threshold时间内的其他记录
                window_end = current_record.timestamp + timedelta(minutes=self.threshold_minutes)

                for j in range(i + 1, len(sorted_records)):
                    if sorted_records[j].timestamp <= window_end:
                        if sorted_records[j].patient_id != current_record.patient_id:
                            conflicting_records.append(sorted_records[j])
                    else:
                        break

                # 如果在threshold时间内访问了多个不同患者，记录冲突
                unique_patients = set(r.patient_id for r in conflicting_records)
                if len(unique_patients) > 1:
                    # 找到最早和最晚的时间点
                    times = [r.timestamp for r in conflicting_records]
                    earliest = min(times)
                    latest = max(times)
                    time_span = (latest - earliest).total_seconds() / 60

                    # 创建描述
                    patient_list = ', '.join(sorted(unique_patients))
                    description = (
                        f"护士{nurse_id}在{time_span:.0f}分钟内巡房{len(conflicting_records)}次，"
                        f"涉及患者：{patient_list}。时间：{earliest.strftime('%H:%M')}-{latest.strftime('%H:%M')}。"
                        f"疑似代填。"
                    )

                    case = ProxyFillerCase(
                        case_type='TIME_CONFLICT',
                        patient_id=','.join(sorted(unique_patients)),
                        nurse_id=nurse_id,
                        timestamp=earliest,
                        description=description,
                        severity='HIGH'
                    )
                    cases.append(case)

                    # 跳过已处理的记录，避免重复
                    break

        return cases


def detect_time_conflict(rounds: List[NursingRoundsRecord], threshold_minutes: int = 5) -> List[ProxyFillerCase]:
    """
    便捷函数：检测时间冲突

    Args:
        rounds: 巡房记录列表
        threshold_minutes: 阈值（默认5分钟）

    Returns:
        ProxyFillerCase列表
    """
    rule = Rule1TimeConflict(threshold_minutes=threshold_minutes)
    return rule.detect(rounds)


class Rule2ConsecutiveAbsence:
    """
    规则2：连续未巡房检测

    检测患者体温单正常记录但连续N天无巡房记录的可疑模式
    - 体温单有记录但连续 threshold_days 无巡房记录 → HIGH severity
    - 体温单有记录但巡房频率显著低于同类患者平均值 → MEDIUM severity

    严重程度：HIGH / MEDIUM
    """

    def __init__(self, threshold_days: int = 3):
        self.threshold_days = threshold_days

    def detect(
        self,
        rounds: List[NursingRoundsRecord],
        vitals: List[VitalSignsRecord]
    ) -> List[ProxyFillerCase]:
        """
        检测连续未巡房

        Args:
            rounds: 巡房记录列表
            vitals: 体温单记录列表
            threshold_days: 连续天数阈值（默认3天）

        Returns:
            ProxyFillerCase列表，case_type='CONSECUTIVE_ABSENCE'
        """
        if not vitals:
            return []

        # 构建患者巡房日期集合
        patient_rounds_dates: Dict[str, set] = defaultdict(set)
        for record in rounds:
            date_str = record.timestamp.strftime('%Y-%m-%d')
            patient_rounds_dates[record.patient_id].add(date_str)

        # 构建患者体温记录日期集合
        patient_vital_dates: Dict[str, set] = defaultdict(set)
        for record in vitals:
            date_str = record.timestamp.strftime('%Y-%m-%d')
            patient_vital_dates[record.patient_id].add(date_str)

        # 获取所有有体温记录的患者
        all_patients_with_vitals = set(patient_vital_dates.keys())

        # 计算平均巡房频率（用于MEDIUM级别检测）
        total_rounds = sum(len(dates) for dates in patient_rounds_dates.values())
        patients_with_rounds = len([p for p in all_patients_with_vitals if p in patient_rounds_dates and len(patient_rounds_dates[p]) > 0])
        avg_rounds_per_patient = total_rounds / patients_with_rounds if patients_with_rounds > 0 else 0

        cases: List[ProxyFillerCase] = []

        for patient_id in all_patients_with_vitals:
            vital_dates = sorted(patient_vital_dates[patient_id])
            rounds_dates = patient_rounds_dates.get(patient_id, set())

            if not vital_dates:
                continue

            # 检查连续N天有体温但无巡房
            if len(vital_dates) >= self.threshold_days:
                # 遍历体温记录日期，找连续未巡房区间
                for i in range(len(vital_dates) - self.threshold_days + 1):
                    consecutive_missing = True
                    missing_start = vital_dates[i]
                    missing_end = vital_dates[i + self.threshold_days - 1]

                    for j in range(i, i + self.threshold_days):
                        if vital_dates[j] in rounds_dates:
                            consecutive_missing = False
                            break

                    if consecutive_missing:
                        # 找到连续threshold_days天有体温但无巡房
                        # 取最后一天体温的时间戳作为参考
                        last_vital = [v for v in vitals if v.patient_id == patient_id and v.timestamp.strftime('%Y-%m-%d') == missing_end][-1]

                        description = (
                            f"患者{patient_id}在{missing_start}至{missing_end}连续{self.threshold_days}天"
                            f"有体温记录但无巡房记录。末次体温：{last_vital.temperature}°C（{last_vital.timestamp.strftime('%Y-%m-%d %H:%M')}）。"
                            f"疑似代填。"
                        )

                        case = ProxyFillerCase(
                            case_type='CONSECUTIVE_ABSENCE',
                            patient_id=patient_id,
                            nurse_id=last_vital.nurse_id,  # 使用末次体温记录的护士ID
                            timestamp=last_vital.timestamp,
                            description=description,
                            severity='HIGH'
                        )
                        cases.append(case)
                        break  # 每个患者只报一次HIGH级别

            # 检查巡房频率显著低于平均值（MEDIUM级别）
            patient_rounds_count = len(patient_rounds_dates.get(patient_id, set()))
            if patient_rounds_count > 0 and avg_rounds_per_patient > 0:
                if patient_rounds_count < avg_rounds_per_patient * 0.5:  # 低于平均值50%
                    vital_count = len(vital_dates)
                    rounds_count = patient_rounds_count

                    # 取该患者最后一次巡房时间
                    last_round = max([r for r in rounds if r.patient_id == patient_id], key=lambda r: r.timestamp, default=None)
                    last_round_time = last_round.timestamp if last_round else None

                    description = (
                        f"患者{patient_id}共有{vital_count}次体温记录但仅{patient_rounds_count}次巡房记录，"
                        f"巡房频率（{patient_rounds_count}/{vital_count}）显著低于全体平均值（{avg_rounds_per_patient:.1f}次/患者）。"
                        f"疑似巡房代填。"
                    )

                    case = ProxyFillerCase(
                        case_type='CONSECUTIVE_ABSENCE',
                        patient_id=patient_id,
                        nurse_id=last_round.nurse_id if last_round else '',
                        timestamp=last_round_time,
                        description=description,
                        severity='MEDIUM'
                    )
                    cases.append(case)

        return cases


def detect_consecutive_absence(
    rounds: List[NursingRoundsRecord],
    vitals: List[VitalSignsRecord],
    threshold_days: int = 3
) -> List[ProxyFillerCase]:
    """
    便捷函数：检测连续未巡房

    Args:
        rounds: 巡房记录列表
        vitals: 体温单记录列表
        threshold_days: 连续天数阈值（默认3天）

    Returns:
        ProxyFillerCase列表
    """
    rule = Rule2ConsecutiveAbsence(threshold_days=threshold_days)
    return rule.detect(rounds, vitals)


class Rule3VitalCrossCheck:
    """
    规则3：体温-巡房交叉检测

    检测体温单由A护士填写但巡房记录由B护士填写且时间戳高度重叠的可疑模式
    - 以 patient_id+timestamp 关联：体温记录和巡房记录时间戳相差不超过30分钟但护士ID不同
    - 结合排班表判断：若A护士在岗但B护士不在岗，则B护士代填体温的可能性高

    严重程度：MEDIUM
    """

    def __init__(self, cross_check_window_minutes: int = 30):
        self.cross_check_window_minutes = cross_check_window_minutes

    def detect(
        self,
        rounds: List[NursingRoundsRecord],
        vitals: List[VitalSignsRecord],
        schedules: List[NurseSchedule] = None
    ) -> List[ProxyFillerCase]:
        """
        检测体温-巡房交叉不一致

        Args:
            rounds: 巡房记录列表
            vitals: 体温单记录列表
            schedules: 排班表列表（可选，用于辅助判断）
            cross_check_window_minutes: 时间窗口阈值（默认30分钟）

        Returns:
            ProxyFillerCase列表，case_type='VITAL_CROSS_MISMATCH', severity='MEDIUM'
        """
        if not rounds or not vitals:
            return []

        # 构建排班表查找字典：{(nurse_id, date): shift_type}
        schedule_map: Dict[Tuple[str, str], str] = {}
        if schedules:
            for sched in schedules:
                schedule_map[(sched.nurse_id, sched.shift_date)] = sched.shift_type

        cases: List[ProxyFillerCase] = []

        # 按患者ID分组
        rounds_by_patient: Dict[str, List[NursingRoundsRecord]] = defaultdict(list)
        for record in rounds:
            rounds_by_patient[record.patient_id].append(record)

        vitals_by_patient: Dict[str, List[VitalSignsRecord]] = defaultdict(list)
        for record in vitals:
            vitals_by_patient[record.patient_id].append(record)

        # 遍历每个患者
        for patient_id in set(rounds_by_patient.keys()) & set(vitals_by_patient.keys()):
            patient_rounds = rounds_by_patient[patient_id]
            patient_vitals = vitals_by_patient[patient_id]

            # 遍历该患者的所有体温记录
            for vital in patient_vitals:
                vital_time = vital.timestamp
                vital_date = vital_time.strftime('%Y-%m-%d')

                # 查找时间接近的巡房记录
                for round_record in patient_rounds:
                    time_diff = abs((round_record.timestamp - vital_time).total_seconds() / 60)

                    if time_diff <= self.cross_check_window_minutes:
                        # 时间戳接近但护士不同
                        if vital.nurse_id != round_record.nurse_id:
                            # 构建描述
                            time_str = vital_time.strftime('%Y-%m-%d %H:%M')
                            description = (
                                f"患者{patient_id}的体温单记录（护士{vital.nurse_id}填写于{time_str}）"
                                f"与巡房记录（护士{round_record.nurse_id}于{round_record.timestamp.strftime('%H:%M')}巡房）"
                                f"时间相差仅{time_diff:.0f}分钟，但护士不同。"
                            )

                            # 如有排班表信息，添加排班判断
                            if schedules:
                                vital_nurse_shift = schedule_map.get((vital.nurse_id, vital_date))
                                round_nurse_shift = schedule_map.get((round_record.nurse_id, vital_date))

                                if vital_nurse_shift and not round_nurse_shift:
                                    description += f"排班表显示护士{vital.nurse_id}当日值班，但护士{round_record.nurse_id}无值班记录，代填可能性高。"
                                elif not vital_nurse_shift and round_nurse_shift:
                                    description += f"排班表显示护士{round_record.nurse_id}当日值班，但护士{vital.nurse_id}无值班记录，代填可能性高。"
                                elif vital_nurse_shift and round_nurse_shift:
                                    description += f"两者均有值班记录，但实际执行人可能为其中一人代填。"

                            description += "疑似代填。"

                            case = ProxyFillerCase(
                                case_type='VITAL_CROSS_MISMATCH',
                                patient_id=patient_id,
                                nurse_id=round_record.nurse_id,
                                timestamp=vital_time,
                                description=description,
                                severity='MEDIUM'
                            )
                            cases.append(case)

        return cases


def detect_vital_cross_mismatch(
    rounds: List[NursingRoundsRecord],
    vitals: List[VitalSignsRecord],
    schedules: List[NurseSchedule] = None,
    cross_check_window_minutes: int = 30
) -> List[ProxyFillerCase]:
    """
    便捷函数：检测体温-巡房交叉不一致

    Args:
        rounds: 巡房记录列表
        vitals: 体温单记录列表
        schedules: 排班表列表（可选）
        cross_check_window_minutes: 时间窗口阈值（默认30分钟）

    Returns:
        ProxyFillerCase列表
    """
    rule = Rule3VitalCrossCheck(cross_check_window_minutes=cross_check_window_minutes)
    return rule.detect(rounds, vitals, schedules)


class Rule4ScheduleMismatch:
    """
    规则4：排班不符检测

    检测巡房记录时间戳与护士排班表不符的可疑模式
    - 护士当日无排班记录但有巡房记录 → severity='HIGH'
    - 护士排班为白班但巡房记录在23:00-06:00（夜班时段）→ severity='MEDIUM'

    严重程度：HIGH / MEDIUM
    """

    def __init__(self):
        pass

    def detect(
        self,
        rounds: List[NursingRoundsRecord],
        schedules: List[NurseSchedule]
    ) -> List[ProxyFillerCase]:
        """
        检测排班不符

        Args:
            rounds: 巡房记录列表
            schedules: 排班表列表

        Returns:
            ProxyFillerCase列表，case_type='SCHEDULE_MISMATCH'
        """
        if not rounds:
            return []

        # 构建排班表查找字典：{(nurse_id, date): shift_type}
        schedule_map: Dict[Tuple[str, str], str] = {}
        if schedules:
            for sched in schedules:
                schedule_map[(sched.nurse_id, sched.shift_date)] = sched.shift_type

        cases: List[ProxyFillerCase] = []

        for record in rounds:
            round_date = record.timestamp.strftime('%Y-%m-%d')
            round_hour = record.timestamp.hour
            nurse_id = record.nurse_id

            # 检查该护士当日是否有排班记录
            if (nurse_id, round_date) not in schedule_map:
                # 护士当日无排班记录但有巡房记录 → HIGH severity
                description = (
                    f"护士{nurse_id}在{round_date}的巡房记录（{record.timestamp.strftime('%H:%M')}）"
                    f"无当日排班记录，疑似代填或漏排班。"
                )
                case = ProxyFillerCase(
                    case_type='SCHEDULE_MISMATCH',
                    patient_id=record.patient_id,
                    nurse_id=nurse_id,
                    timestamp=record.timestamp,
                    description=description,
                    severity='HIGH'
                )
                cases.append(case)
            else:
                # 护士当日有排班，检查白班/夜班时段是否匹配
                shift_type = schedule_map[(nurse_id, round_date)]

                # 夜班时段：23:00-06:00
                is_night_shift_hour = round_hour >= 23 or round_hour < 6

                if shift_type == 'day' and is_night_shift_hour:
                    # 排班为白班但实际在夜班时段巡房 → MEDIUM severity
                    description = (
                        f"护士{nurse_id}在{round_date}排班为白班，"
                        f"但巡房记录时间在夜班时段（{record.timestamp.strftime('%H:%M')}），疑似代填。"
                    )
                    case = ProxyFillerCase(
                        case_type='SCHEDULE_MISMATCH',
                        patient_id=record.patient_id,
                        nurse_id=nurse_id,
                        timestamp=record.timestamp,
                        description=description,
                        severity='MEDIUM'
                    )
                    cases.append(case)

        return cases


def detect_schedule_mismatch(
    rounds: List[NursingRoundsRecord],
    schedules: List[NurseSchedule]
) -> List[ProxyFillerCase]:
    """
    便捷函数：检测排班不符

    Args:
        rounds: 巡房记录列表
        schedules: 排班表列表

    Returns:
        ProxyFillerCase列表
    """
    rule = Rule4ScheduleMismatch()
    return rule.detect(rounds, schedules)


if __name__ == '__main__':
    # 简单测试
    from datetime import datetime

    print("=== Rule1 时间冲突检测 测试 ===")

    # 测试数据：正常情况
    normal_records = [
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 9, 0), 'day'),  # 1小时后，正常
        NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 10, 10, 0), 'day'),  # 1小时后，正常
    ]

    # 测试数据：可疑情况 - 4分钟内巡房2个患者
    suspicious_records = [
        NursingRoundsRecord('P003', 'N003', datetime(2024, 1, 11, 8, 0), 'day'),
        NursingRoundsRecord('P004', 'N003', datetime(2024, 1, 11, 8, 4), 'day'),  # 仅4分钟后，疑似代填
    ]

    # 测试正常数据
    print("\n--- 正常数据测试 ---")
    cases = detect_time_conflict(normal_records, threshold_minutes=5)
    print(f"检测到{len(cases)}个可疑案例")
    for case in cases:
        print(f"  {case}")

    # 测试可疑数据
    print("\n--- 可疑数据测试 ---")
    cases = detect_time_conflict(suspicious_records, threshold_minutes=5)
    print(f"检测到{len(cases)}个可疑案例")
    for case in cases:
        print(f"  {case}")
        print(f"  描述: {case.description}")

    print("\n=== Rule2 连续未巡房检测 测试 ===")

    # 测试数据：正常情况 - P001每天都有巡房
    normal_rounds = [
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 30), 'day'),
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 30), 'day'),
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 12, 8, 30), 'day'),
    ]
    normal_vitals = [
        VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
        VitalSignsRecord('P001', 'N001', datetime(2024, 1, 11, 8, 0), 36.6, '118/78', 70),
        VitalSignsRecord('P001', 'N001', datetime(2024, 1, 12, 8, 0), 36.4, '122/82', 74),
    ]

    # 测试数据：可疑情况 - P005连续3天有体温但无巡房
    suspicious_rounds = [
        NursingRoundsRecord('P005', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        NursingRoundsRecord('P005', 'N001', datetime(2024, 1, 11, 8, 0), 'day'),
        # 01-12, 01-13, 01-14 有体温但无巡房
    ]
    suspicious_vitals = [
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '118/76', 70),
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 11, 8, 0), 36.4, '120/78', 72),
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 12, 8, 0), 36.6, '122/80', 74),
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 13, 8, 0), 36.5, '120/78', 72),
        VitalSignsRecord('P005', 'N001', datetime(2024, 1, 14, 8, 0), 36.4, '118/76', 70),
    ]

    # 测试正常数据
    print("\n--- 正常数据测试 ---")
    cases = detect_consecutive_absence(normal_rounds, normal_vitals, threshold_days=3)
    print(f"检测到{len(cases)}个可疑案例")
    for case in cases:
        print(f"  {case}")

    # 测试可疑数据
    print("\n--- 可疑数据测试 (连续3天有体温无巡房) ---")
    cases = detect_consecutive_absence(suspicious_rounds, suspicious_vitals, threshold_days=3)
    print(f"检测到{len(cases)}个可疑案例")
    for case in cases:
        print(f"  {case}")
        print(f"  描述: {case.description}")

    print("\n=== Rule3 体温-巡房交叉检测 测试 ===")

    # 测试数据：正常情况 - 护士相同
    normal_rounds_3 = [
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 30), 'day'),
    ]
    normal_vitals_3 = [
        VitalSignsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 36.5, '120/80', 72),
    ]

    # 测试数据：可疑情况 - 护士不同但时间接近
    suspicious_rounds_3 = [
        NursingRoundsRecord('P002', 'N001', datetime(2024, 1, 11, 8, 25), 'day'),
    ]
    suspicious_vitals_3 = [
        VitalSignsRecord('P002', 'N002', datetime(2024, 1, 11, 8, 30), 36.5, '120/80', 72),  # 护士不同
    ]

    # 测试正常数据
    print("\n--- 正常数据测试 ---")
    cases = detect_vital_cross_mismatch(normal_rounds_3, normal_vitals_3, cross_check_window_minutes=30)
    print(f"检测到{len(cases)}个可疑案例")
    for case in cases:
        print(f"  {case}")

    # 测试可疑数据
    print("\n--- 可疑数据测试 (护士不同但时间接近) ---")
    cases = detect_vital_cross_mismatch(suspicious_rounds_3, suspicious_vitals_3, cross_check_window_minutes=30)
    print(f"检测到{len(cases)}个可疑案例")
    for case in cases:
        print(f"  {case}")
        print(f"  描述: {case.description}")

    print("\n=== Rule4 排班不符检测 测试 ===")

    # 测试数据：正常情况 - 护士当日有排班且白班在白天
    normal_rounds_4 = [
        NursingRoundsRecord('P001', 'N001', datetime(2024, 1, 10, 8, 0), 'day'),
        NursingRoundsRecord('P001', 'N002', datetime(2024, 1, 10, 20, 0), 'night'),  # 夜班护士20:00巡房，正常
    ]
    normal_schedules_4 = [
        NurseSchedule('N001', '2024-01-10', 'day'),
        NurseSchedule('N002', '2024-01-10', 'night'),
    ]

    # 测试数据：可疑情况1 - 护士当日无排班但有巡房记录
    suspicious_rounds_4a = [
        NursingRoundsRecord('P002', 'N004', datetime(2024, 1, 11, 8, 0), 'day'),  # N004当日无排班
    ]
    suspicious_schedules_4a = [
        NurseSchedule('N001', '2024-01-11', 'day'),
        NurseSchedule('N002', '2024-01-11', 'day'),
        # N004 无排班
    ]

    # 测试数据：可疑情况2 - 护士排班为白班但巡房在夜班时段(23:00)
    suspicious_rounds_4b = [
        NursingRoundsRecord('P003', 'N001', datetime(2024, 1, 12, 23, 30), 'night'),  # N001排班白班，但23:30巡房
    ]
    suspicious_schedules_4b = [
        NurseSchedule('N001', '2024-01-12', 'day'),  # 白班
    ]

    # 测试正常数据
    print("\n--- 正常数据测试 ---")
    cases = detect_schedule_mismatch(normal_rounds_4, normal_schedules_4)
    print(f"检测到{len(cases)}个可疑案例")
    for case in cases:
        print(f"  {case}")

    # 测试可疑数据1：当日无排班
    print("\n--- 可疑数据测试 (当日无排班但有巡房) ---")
    cases = detect_schedule_mismatch(suspicious_rounds_4a, suspicious_schedules_4a)
    print(f"检测到{len(cases)}个可疑案例")
    for case in cases:
        print(f"  {case}")
        print(f"  描述: {case.description}")

    # 测试可疑数据2：白班护士夜班时段巡房
    print("\n--- 可疑数据测试 (白班护士夜班时段巡房) ---")
    cases = detect_schedule_mismatch(suspicious_rounds_4b, suspicious_schedules_4b)
    print(f"检测到{len(cases)}个可疑案例")
    for case in cases:
        print(f"  {case}")
        print(f"  描述: {case.description}")
