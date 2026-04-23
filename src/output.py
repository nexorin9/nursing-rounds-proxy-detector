"""
Ledger输出格式化器 - 护理巡房代填检测器
将检测结果格式化为Ledger台账样式（CLI表格、JSON、CSV导出）
"""

import csv
import json
import os
import sys
from typing import List, Dict, Any
from datetime import datetime

from .models import ProxyFillerCase


# 案例类型中文映射
CASE_TYPE_LABELS = {
    'TIME_CONFLICT': '时间冲突',
    'CONSECUTIVE_ABSENCE': '连续未巡房',
    'VITAL_CROSS_MISMATCH': '体温-巡房交叉异常',
    'SCHEDULE_MISMATCH': '排班不符',
}

# 严重程度中文映射
SEVERITY_LABELS = {
    'HIGH': '高危',
    'MEDIUM': '中危',
}


# ANSI 颜色码（跨平台支持）
class Colors:
    """跨平台ANSI颜色支持"""
    # 颜色码
    RED = '\033[91m'
    YELLOW = '\033[93m'
    GREEN = '\033[92m'
    CYAN = '\033[96m'
    BOLD = '\033[1m'
    DIM = '\033[2m'
    RESET = '\033[0m'

    # Windows Git Bash / 旧版 Windows cmd 支持
    _enabled = None

    @classmethod
    def enable_colors(cls) -> None:
        """
        启用ANSI颜色支持。
        在Windows Git Bash/msys2下自动检测并启用。
        在不支持的Windows终端下静默降级。
        """
        if cls._enabled is not None:
            return

        cls._enabled = False

        # Windows 平台
        if sys.platform == 'win32':
            # Git Bash / msys2 环境（TERM设置了颜色支持）
            if os.environ.get('TERM') in ('xterm', 'xterm-256color', 'cygwin', 'linux'):
                cls._enabled = True
            else:
                # 尝试在 Windows cmd 中启用 ANSI
                try:
                    os.system('color >NUL 2>NUL')
                    # 使用 ctypes 启用 ANSI
                    import ctypes
                    kernel32 = ctypes.windll.kernel32
                    ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
                    INVALID_HANDLE_VALUE = -1
                    stdout_handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
                    if stdout_handle != INVALID_HANDLE_VALUE:
                        kernel32.SetConsoleMode(stdout_handle, kernel32.GetConsoleMode(stdout_handle) | ENABLE_VIRTUAL_TERMINAL_PROCESSING)
                        cls._enabled = True
                except Exception:
                    pass
        else:
            # Linux / macOS
            cls._enabled = True

    @classmethod
    def is_enabled(cls) -> bool:
        """检查颜色是否启用"""
        if cls._enabled is None:
            cls.enable_colors()
        return cls._enabled

    @classmethod
    def red(cls, text: str) -> str:
        """红色（高危）"""
        if cls.is_enabled():
            return f"{cls.RED}{text}{cls.RESET}"
        return text

    @classmethod
    def yellow(cls, text: str) -> str:
        """黄色（中危）"""
        if cls.is_enabled():
            return f"{cls.YELLOW}{text}{cls.RESET}"
        return text

    @classmethod
    def bold(cls, text: str) -> str:
        """粗体"""
        if cls.is_enabled():
            return f"{cls.BOLD}{text}{cls.RESET}"
        return text

    @classmethod
    def dim(cls, text: str) -> str:
        """暗淡"""
        if cls.is_enabled():
            return f"{cls.DIM}{text}{cls.RESET}"
        return text

    @classmethod
    def cyan(cls, text: str) -> str:
        """青色（标题）"""
        if cls.is_enabled():
            return f"{cls.CYAN}{text}{cls.RESET}"
        return text


# 初始化颜色支持（模块加载时自动检测）
Colors.enable_colors()


def format_ledger_cli(cases: List[ProxyFillerCase], hospital_name: str = None, page: int = 1) -> str:
    """
    格式化输出为CLI表格形式（中文台账风格，含颜色高亮）

    Args:
        cases: 可疑案例列表
        hospital_name: 医院名称占位符（可选，用于台账头部）
        page: 页码（可选，默认第1页）

    Returns:
        格式化后的CLI表格字符串（带ANSI颜色，在不支持的终端自动降级）
    """
    if not cases:
        return Colors.dim("未检测到可疑案例。")

    now = datetime.now().strftime("%Y-%m-%d")
    hospital = hospital_name or "【医院名称】"

    # 台账头部
    header_box_width = 120
    inner_width = header_box_width - 4

    lines = []

    # 顶部边框
    lines.append(Colors.bold(Colors.cyan("╔" + "═" * inner_width + "╗")))
    # 标题行
    title_text = f"  护理巡房代填可疑案例台账  "
    padding = inner_width - len(title_text)
    lines.append(Colors.bold(Colors.cyan(f"║{title_text}{' ' * padding}║")))
    # 分隔线
    lines.append(Colors.bold(Colors.cyan("╠" + "═" * inner_width + "╣")))
    # 信息行：医院名称 | 日期 | 页码
    info_left = f"医院：{hospital}"
    info_mid = f"生成日期：{now}"
    info_right = f"第 {page} 页"
    info_line = f"║  {info_left:<30}  {info_mid:^40}  {info_right:>30}  ║"
    lines.append(Colors.bold(Colors.cyan(info_line)))
    # 底部边框
    lines.append(Colors.bold(Colors.cyan("╚" + "═" * inner_width + "╝")))

    # 表头
    col_header = f"{'序号':^5}│{'类型':^18}│{'患者ID':^10}│{'护士ID':^10}│{'时间戳':^22}│{'严重程度':^8}│{'描述':^38}"
    sep_line = "─" * 5 + "┼" + "─" * 18 + "┼" + "─" * 10 + "┼" + "─" * 10 + "┼" + "─" * 22 + "┼" + "─" * 8 + "┼" + "─" * 38

    lines.append("")
    lines.append(Colors.bold(f"{'序号':^5}│{'类型':^18}│{'患者ID':^10}│{'护士ID':^10}│{'时间戳':^22}│{'严重程度':^8}│{'描述':^38}"))
    lines.append(Colors.dim(sep_line))

    for idx, case in enumerate(cases, start=1):
        case_type = CASE_TYPE_LABELS.get(case.case_type, case.case_type)
        severity_label = SEVERITY_LABELS.get(case.severity, case.severity)

        # 严重程度颜色高亮
        if case.severity == 'HIGH':
            severity_display = Colors.red(severity_label)
        elif case.severity == 'MEDIUM':
            severity_display = Colors.yellow(severity_label)
        else:
            severity_display = severity_label

        timestamp_str = case.timestamp.strftime("%Y-%m-%d %H:%M:%S") if case.timestamp else "N/A"

        # 截断描述，避免表格过长
        desc = case.description[:36] + ".." if len(case.description) > 38 else case.description

        row = f"{idx:^5}│{case_type:^18}│{case.patient_id:^10}│{case.nurse_id:^10}│{timestamp_str:^22}│{severity_display:^8}│{desc:^38}"
        lines.append(row)

    lines.append(Colors.dim(sep_line))

    return "\n".join(lines)


def format_ledger_json(cases: List[ProxyFillerCase]) -> str:
    """
    格式化输出为JSON格式

    Args:
        cases: 可疑案例列表

    Returns:
        格式化后的JSON字符串
    """
    if not cases:
        return json.dumps({"cases": [], "total": 0}, ensure_ascii=False, indent=2)

    result = {
        "total": len(cases),
        "cases": [case.to_dict() for case in cases]
    }

    return json.dumps(result, ensure_ascii=False, indent=2)


def export_csv(cases: List[ProxyFillerCase], path: str) -> None:
    """
    导出案例列表为CSV文件

    Args:
        cases: 可疑案例列表
        path: 输出文件路径
    """
    fieldnames = ['case_type', 'patient_id', 'nurse_id', 'timestamp', 'description', 'severity']

    with open(path, 'w', newline='', encoding='utf-8-sig') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()

        for case in cases:
            row = {
                'case_type': case.case_type,
                'patient_id': case.patient_id,
                'nurse_id': case.nurse_id,
                'timestamp': case.timestamp.strftime("%Y-%m-%d %H:%M:%S") if case.timestamp else "",
                'description': case.description,
                'severity': case.severity,
            }
            writer.writerow(row)


def summary_text(summary: Dict[str, Any]) -> str:
    """
    生成中文汇总文本（带颜色高亮）

    Args:
        summary: 统计汇总字典（来自 engine.summary()）

    Returns:
        中文汇总字符串（带ANSI颜色，在不支持的终端自动降级）
    """
    total = summary.get('total', 0)
    by_severity = summary.get('by_severity', {})
    by_type = summary.get('by_type', {})

    high_count = by_severity.get('HIGH', 0)
    medium_count = by_severity.get('MEDIUM', 0)

    lines = []

    if total == 0:
        lines.append(Colors.dim("未检测到可疑案例。"))
        return "\n".join(lines)

    # 标题
    lines.append(Colors.bold(Colors.cyan("━━━ 统计汇总 ━━━")))

    # 总览
    lines.append(f"  共发现 {Colors.bold(str(total))} 条可疑代填记录：")

    # 高危/中危计数（带颜色）
    high_label = Colors.red(f"高危（疑似代填）")
    medium_label = Colors.yellow(f"中危（需进一步核查）")
    lines.append(f"    · {high_label}: {Colors.red(str(high_count))} 条")
    lines.append(f"    · {medium_label}: {Colors.yellow(str(medium_count))} 条")

    if by_type:
        lines.append("")
        lines.append(Colors.bold("按类型分布："))
        for case_type, count in by_type.items():
            type_label = CASE_TYPE_LABELS.get(case_type, case_type)
            lines.append(f"    · {type_label}: {count} 条")

    lines.append(Colors.dim("─" * 30))

    return "\n".join(lines)


def format_case_type_label(case_type: str) -> str:
    """获取案例类型的中文标签"""
    return CASE_TYPE_LABELS.get(case_type, case_type)


def format_severity_label(severity: str) -> str:
    """获取严重程度的中文标签"""
    return SEVERITY_LABELS.get(severity, severity)


if __name__ == '__main__':
    # Dry-run 测试
    from datetime import datetime

    print("=== Ledger输出格式化器 Dry-run 测试 ===\n")

    # 构造测试案例
    test_cases = [
        ProxyFillerCase(
            case_type='TIME_CONFLICT',
            patient_id='P003',
            nurse_id='N003',
            timestamp=datetime(2024, 1, 11, 8, 4),
            description='护士N003在4分钟内完成2次巡房（08:00-P003, 08:04-P004），疑似代填',
            severity='HIGH'
        ),
        ProxyFillerCase(
            case_type='CONSECUTIVE_ABSENCE',
            patient_id='P005',
            nurse_id='N001',
            timestamp=datetime(2024, 1, 12, 8, 0),
            description='患者P005连续3天(01-12至01-14)有体温记录但无巡房，疑似代填',
            severity='HIGH'
        ),
        ProxyFillerCase(
            case_type='SCHEDULE_MISMATCH',
            patient_id='P005',
            nurse_id='N004',
            timestamp=datetime(2024, 1, 11, 8, 0),
            description='护士N004当日无排班记录但有巡房记录，疑似顶班代填',
            severity='HIGH'
        ),
        ProxyFillerCase(
            case_type='VITAL_CROSS_MISMATCH',
            patient_id='P002',
            nurse_id='N001',
            timestamp=datetime(2024, 1, 10, 8, 25),
            description='体温单由N002填写(08:30)但巡房由N001记录(08:25)，时间重叠5分钟但护士不同',
            severity='MEDIUM'
        ),
    ]

    # 测试 summary 字典
    test_summary = {
        'total': 4,
        'by_type': {
            'TIME_CONFLICT': 1,
            'CONSECUTIVE_ABSENCE': 1,
            'SCHEDULE_MISMATCH': 1,
            'VITAL_CROSS_MISMATCH': 1,
        },
        'by_severity': {
            'HIGH': 3,
            'MEDIUM': 1,
        },
        'by_type_and_severity': {
            'TIME_CONFLICT': {'HIGH': 1},
            'CONSECUTIVE_ABSENCE': {'HIGH': 1},
            'SCHEDULE_MISMATCH': {'HIGH': 1},
            'VITAL_CROSS_MISMATCH': {'MEDIUM': 1},
        }
    }

    print("--- CLI 格式输出 ---")
    print(format_ledger_cli(test_cases))
    print()

    print("--- JSON 格式输出 ---")
    print(format_ledger_json(test_cases))
    print()

    print("--- 统计汇总 ---")
    print(summary_text(test_summary))
    print()

    print("--- CSV 导出（写入 /tmp/test_cases.csv）---")
    export_csv(test_cases, '/tmp/test_cases.csv')
    print("CSV 导出成功！")
    print()

    print("=== 测试完成 ===")