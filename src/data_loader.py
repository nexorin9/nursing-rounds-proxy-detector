"""
CSV数据加载器
支持从CSV文件加载护理巡房记录、体温单和排班表数据
自动识别GBK/UTF-8编码
"""

import csv
from datetime import datetime
from typing import List, Optional
from pathlib import Path


# 自定义异常类
class DataLoadError(Exception):
    """数据加载基础异常"""
    pass


class EmptyCSVError(DataLoadError):
    """CSV文件为空（无有效数据行）"""
    pass


class CSVEncodingError(DataLoadError):
    """CSV文件编码错误"""
    pass


class InvalidCSVFormatError(DataLoadError):
    """CSV文件格式错误"""
    pass


from .models import (
    NursingRoundsRecord,
    VitalSignsRecord,
    NurseSchedule,
    DataBundle,
)


# 常用日期格式列表
DATE_FORMATS = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d",
    "%Y-%m-%d",
]


def _try_parse_datetime(date_str: str) -> Optional[datetime]:
    """尝试多种日期格式解析时间戳"""
    if not date_str or not date_str.strip():
        return None
    date_str = date_str.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    return None


def _detect_encoding(file_path: str) -> str:
    """检测文件编码，优先检测UTF-8 BOM，然后尝试GBK"""
    # 首先检查是否UTF-8 BOM
    with open(file_path, 'rb') as f:
        first_bytes = f.read(3)
        if first_bytes.startswith(b'\xef\xbb\xbf'):
            return 'utf-8-sig'

    # 然后尝试其他编码
    encodings = ['gbk', 'utf-8']
    for enc in encodings:
        try:
            with open(file_path, 'r', encoding=enc) as f:
                f.read(1024)
            return enc
        except (UnicodeDecodeError, LookupError):
            continue
    return 'utf-8'


def load_rounds_csv(path: str) -> List[NursingRoundsRecord]:
    """
    加载护理巡房记录CSV

    CSV格式（应包含表头）：
    patient_id,nurse_id,timestamp,shift_type
    P001,N001,2024-01-15 08:00:00,day

    异常：
    - CSVEncodingError: 文件编码不支持
    - InvalidCSVFormatError: CSV格式错误（缺少必要列）
    - EmptyCSVError: 文件为空或无有效数据行
    """
    records: List[NursingRoundsRecord] = []

    # 检测编码
    encoding = _detect_encoding(path)

    try:
        with open(path, 'r', encoding=encoding, newline='') as f:
            reader = csv.DictReader(f)

            # 检查CSV是否有表头
            if reader.fieldnames is None:
                raise InvalidCSVFormatError(f"巡房记录CSV文件格式错误：无法读取表头，请检查文件内容")

            # 检查必要列
            required_cols = {'patient_id', 'nurse_id', 'timestamp'}
            missing_cols = required_cols - set(reader.fieldnames)
            if missing_cols:
                raise InvalidCSVFormatError(f"巡房记录CSV缺少必要列：{', '.join(missing_cols)}，请检查表头")

            row_count = 0
            skipped_invalid = 0
            for row in reader:
                row_count += 1
                # 跳过nurse_id为空的行
                nurse_id = row.get('nurse_id', '').strip()
                if not nurse_id:
                    skipped_invalid += 1
                    continue

                # 解析时间戳
                ts_str = row.get('timestamp', '').strip()
                timestamp = _try_parse_datetime(ts_str)
                if timestamp is None:
                    skipped_invalid += 1
                    continue

                record = NursingRoundsRecord(
                    patient_id=row.get('patient_id', '').strip(),
                    nurse_id=nurse_id,
                    timestamp=timestamp,
                    shift_type=row.get('shift_type', '').strip().lower(),
                )
                records.append(record)

            # 检查是否无有效数据行
            if len(records) == 0:
                if row_count == 0:
                    raise EmptyCSVError(f"巡房记录文件无数据行（只有表头或文件为空），请检查文件内容")
                else:
                    raise EmptyCSVError(f"巡房记录文件无有效数据行（全部 {skipped_invalid} 行因护士ID为空或时间格式错误被跳过），请检查数据")

    except csv.Error as e:
        raise InvalidCSVFormatError(f"巡房记录CSV解析失败：{e}")
    except UnicodeDecodeError as e:
        raise CSVEncodingError(f"巡房记录文件编码错误：无法使用 GBK/UTF-8 编码读取，请保存为 UTF-8 格式后重试")

    return records


def load_vitals_csv(path: str) -> List[VitalSignsRecord]:
    """
    加载体温单CSV

    CSV格式（应包含表头）：
    patient_id,nurse_id,timestamp,temperature,bp,pulse
    P001,N001,2024-01-15 08:00:00,36.5,120/80,72

    异常：
    - CSVEncodingError: 文件编码不支持
    - InvalidCSVFormatError: CSV格式错误（缺少必要列）
    - EmptyCSVError: 文件为空或无有效数据行
    """
    records: List[VitalSignsRecord] = []

    # 检测编码
    encoding = _detect_encoding(path)

    try:
        with open(path, 'r', encoding=encoding, newline='') as f:
            reader = csv.DictReader(f)

            # 检查CSV是否有表头
            if reader.fieldnames is None:
                raise InvalidCSVFormatError(f"体温单CSV文件格式错误：无法读取表头，请检查文件内容")

            # 检查必要列
            required_cols = {'patient_id', 'nurse_id', 'timestamp'}
            missing_cols = required_cols - set(reader.fieldnames)
            if missing_cols:
                raise InvalidCSVFormatError(f"体温单CSV缺少必要列：{', '.join(missing_cols)}，请检查表头")

            row_count = 0
            skipped_invalid = 0
            for row in reader:
                row_count += 1
                # 跳过nurse_id为空的行
                nurse_id = row.get('nurse_id', '').strip()
                if not nurse_id:
                    skipped_invalid += 1
                    continue

                # 解析时间戳
                ts_str = row.get('timestamp', '').strip()
                timestamp = _try_parse_datetime(ts_str)
                if timestamp is None:
                    skipped_invalid += 1
                    continue

                # 解析体温（可能为空或非数字）
                temp_str = row.get('temperature', '').strip()
                temperature: Optional[float] = None
                if temp_str:
                    try:
                        temperature = float(temp_str)
                    except ValueError:
                        pass

                # 解析脉搏
                pulse_str = row.get('pulse', '').strip()
                pulse: Optional[int] = None
                if pulse_str:
                    try:
                        pulse = int(pulse_str)
                    except ValueError:
                        pass

                record = VitalSignsRecord(
                    patient_id=row.get('patient_id', '').strip(),
                    nurse_id=nurse_id,
                    timestamp=timestamp,
                    temperature=temperature,
                    bp=row.get('bp', '').strip() or None,
                    pulse=pulse,
                )
                records.append(record)

            # 检查是否无有效数据行
            if len(records) == 0:
                if row_count == 0:
                    raise EmptyCSVError(f"体温单文件无数据行（只有表头或文件为空），请检查文件内容")
                else:
                    raise EmptyCSVError(f"体温单文件无有效数据行（全部 {skipped_invalid} 行因护士ID为空或时间格式错误被跳过），请检查数据")

    except csv.Error as e:
        raise InvalidCSVFormatError(f"体温单CSV解析失败：{e}")
    except UnicodeDecodeError as e:
        raise CSVEncodingError(f"体温单文件编码错误：无法使用 GBK/UTF-8 编码读取，请保存为 UTF-8 格式后重试")

    return records


def load_schedules_csv(path: str) -> List[NurseSchedule]:
    """
    加载护士排班表CSV

    CSV格式（应包含表头）：
    nurse_id,shift_date,shift_type
    N001,2024-01-15,day

    异常：
    - CSVEncodingError: 文件编码不支持
    - InvalidCSVFormatError: CSV格式错误（缺少必要列）
    - EmptyCSVError: 文件为空或无有效数据行
    """
    records: List[NurseSchedule] = []

    # 检测编码
    encoding = _detect_encoding(path)

    try:
        with open(path, 'r', encoding=encoding, newline='') as f:
            reader = csv.DictReader(f)

            # 检查CSV是否有表头
            if reader.fieldnames is None:
                raise InvalidCSVFormatError(f"排班表CSV文件格式错误：无法读取表头，请检查文件内容")

            # 检查必要列
            required_cols = {'nurse_id', 'shift_date'}
            missing_cols = required_cols - set(reader.fieldnames)
            if missing_cols:
                raise InvalidCSVFormatError(f"排班表CSV缺少必要列：{', '.join(missing_cols)}，请检查表头")

            row_count = 0
            skipped_invalid = 0
            for row in reader:
                row_count += 1
                # 跳过nurse_id为空的行
                nurse_id = row.get('nurse_id', '').strip()
                if not nurse_id:
                    skipped_invalid += 1
                    continue

                record = NurseSchedule(
                    nurse_id=nurse_id,
                    shift_date=row.get('shift_date', '').strip(),
                    shift_type=row.get('shift_type', '').strip().lower(),
                )
                records.append(record)

            # 检查是否无有效数据行
            if len(records) == 0:
                if row_count == 0:
                    raise EmptyCSVError(f"排班表文件无数据行（只有表头或文件为空），请检查文件内容")
                else:
                    raise EmptyCSVError(f"排班表文件无有效数据行（全部 {skipped_invalid} 行因护士ID为空被跳过），请检查数据")

    except csv.Error as e:
        raise InvalidCSVFormatError(f"排班表CSV解析失败：{e}")
    except UnicodeDecodeError as e:
        raise CSVEncodingError(f"排班表文件编码错误：无法使用 GBK/UTF-8 编码读取，请保存为 UTF-8 格式后重试")

    return records


def load_all(paths: dict) -> DataBundle:
    """
    加载所有数据源

    paths格式:
    {
        'rounds': 'data/rounds.csv',
        'vitals': 'data/vitals.csv',
        'schedules': 'data/schedules.csv'
    }
    """
    rounds = load_rounds_csv(paths['rounds']) if paths.get('rounds') else []
    vitals = load_vitals_csv(paths['vitals']) if paths.get('vitals') else []
    schedules = load_schedules_csv(paths['schedules']) if paths.get('schedules') else []

    return DataBundle(rounds=rounds, vitals=vitals, schedules=schedules)


if __name__ == '__main__':
    # Dry-run 测试
    import sys
    from pathlib import Path

    print("=== CSV数据加载器 Dry-run 测试 ===")

    # 尝试加载样例数据（如果存在）
    data_dir = Path(__file__).parent.parent / 'data'

    test_files = {
        'rounds': data_dir / 'sample_rounds.csv',
        'vitals': data_dir / 'sample_vitals.csv',
        'schedules': data_dir / 'sample_schedules.csv',
    }

    for key, path in test_files.items():
        if path.exists():
            print(f"\n加载 {key}: {path}")
            try:
                if key == 'rounds':
                    records = load_rounds_csv(str(path))
                elif key == 'vitals':
                    records = load_vitals_csv(str(path))
                else:
                    records = load_schedules_csv(str(path))
                print(f"  成功加载 {len(records)} 条记录")
                if records:
                    print(f"  示例: {records[0]}")
            except Exception as e:
                print(f"  加载失败: {e}")
        else:
            print(f"\n{key} 文件不存在: {path}")

    print("\n=== Dry-run 完成 ===")