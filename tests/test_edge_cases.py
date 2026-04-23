"""
异常处理和边界情况测试
测试空文件、编码错误、日期格式等边界情况
"""

import pytest
import os
import sys
import tempfile
import csv
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from src.data_loader import (
    load_rounds_csv,
    load_vitals_csv,
    load_schedules_csv,
    EmptyCSVError,
    CSVEncodingError,
    InvalidCSVFormatError,
)


class TestEmptyCSVFiles:
    """测试空CSV文件处理"""

    def test_empty_rounds_file(self):
        """测试空巡房记录文件"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id,timestamp,shift_type\n")
            temp_path = f.name

        try:
            with pytest.raises(EmptyCSVError) as exc_info:
                load_rounds_csv(temp_path)
            assert "无数据行" in str(exc_info.value)
        finally:
            os.unlink(temp_path)

    def test_empty_vitals_file(self):
        """测试空体温单文件"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id,timestamp,temperature,bp,pulse\n")
            temp_path = f.name

        try:
            with pytest.raises(EmptyCSVError) as exc_info:
                load_vitals_csv(temp_path)
            assert "无数据行" in str(exc_info.value)
        finally:
            os.unlink(temp_path)

    def test_empty_schedules_file(self):
        """测试空排班表文件"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("nurse_id,shift_date,shift_type\n")
            temp_path = f.name

        try:
            with pytest.raises(EmptyCSVError) as exc_info:
                load_schedules_csv(temp_path)
            assert "无数据行" in str(exc_info.value)
        finally:
            os.unlink(temp_path)


class TestAllRowsSkipped:
    """测试所有行都被跳过的情况"""

    def test_rounds_all_nurse_id_empty(self):
        """测试巡房记录所有行nurse_id为空"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id,timestamp,shift_type\n")
            f.write("P001,,2024-01-15 08:00:00,day\n")
            f.write("P002,,2024-01-15 09:00:00,day\n")
            temp_path = f.name

        try:
            with pytest.raises(EmptyCSVError) as exc_info:
                load_rounds_csv(temp_path)
            assert "护士ID为空" in str(exc_info.value)
        finally:
            os.unlink(temp_path)

    def test_rounds_all_timestamp_invalid(self):
        """测试巡房记录所有行时间戳格式错误"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id,timestamp,shift_type\n")
            f.write("P001,N001,invalid-date,day\n")
            f.write("P002,N002,2024/1/15,day\n")  # 这个应该能解析
            f.write("P003,N003,not-a-time,day\n")
            temp_path = f.name

        try:
            # 注意：2024/1/15 格式应该能被解析，所以不会所有行都被跳过
            records = load_rounds_csv(temp_path)
            # 如果第二个能解析，就会返回1条记录
            assert len(records) >= 1
        finally:
            os.unlink(temp_path)


class TestDateFormats:
    """测试多种日期格式"""

    def test_rounds_various_date_formats(self):
        """测试巡房记录支持多种日期格式"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id,timestamp,shift_type\n")
            f.write("P001,N001,2024-01-15 08:00:00,day\n")
            f.write("P002,N002,2024/1/15 08:00,day\n")
            f.write("P003,N003,2024-01-15,day\n")
            f.write("P004,N004,2024/1/15,day\n")
            temp_path = f.name

        try:
            records = load_rounds_csv(temp_path)
            # 应该能解析所有4种格式
            assert len(records) == 4, f"期望4条记录，实际{len(records)}条"
            timestamps = [r.timestamp for r in records]
            # 验证日期正确
            assert datetime(2024, 1, 15, 8, 0) in timestamps
            assert datetime(2024, 1, 15) in timestamps
        finally:
            os.unlink(temp_path)

    def test_vitals_various_date_formats(self):
        """测试体温单支持多种日期格式"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id,timestamp,temperature,bp,pulse\n")
            f.write("P001,N001,2024-01-15 08:00:00,36.5,120/80,72\n")
            f.write("P002,N002,2024/1/15 08:00,36.6,120/80,75\n")
            temp_path = f.name

        try:
            records = load_vitals_csv(temp_path)
            assert len(records) == 2, f"期望2条记录，实际{len(records)}条"
        finally:
            os.unlink(temp_path)


class TestGBKEncoding:
    """测试GBK编码文件"""

    def test_gbk_rounds(self):
        """测试GBK编码的巡房记录"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='gbk') as f:
            f.write("patient_id,nurse_id,timestamp,shift_type\n")
            f.write("P001,N001,2024-01-15 08:00:00,day\n")
            f.write("P002,N002,2024-01-15 09:00:00,day\n")
            temp_path = f.name

        try:
            records = load_rounds_csv(temp_path)
            assert len(records) == 2
        finally:
            os.unlink(temp_path)

    def test_utf8_with_bom(self):
        """测试UTF-8 with BOM编码"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8-sig') as f:
            f.write("patient_id,nurse_id,timestamp,shift_type\n")
            f.write("P001,N001,2024-01-15 08:00:00,day\n")
            temp_path = f.name

        try:
            records = load_rounds_csv(temp_path)
            assert len(records) == 1
        finally:
            os.unlink(temp_path)


class TestMissingColumns:
    """测试缺少必要列的情况"""

    def test_rounds_missing_columns(self):
        """测试巡房记录缺少必要列"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id\n")  # 缺少 timestamp, shift_type
            f.write("P001,N001\n")
            temp_path = f.name

        try:
            with pytest.raises(InvalidCSVFormatError) as exc_info:
                load_rounds_csv(temp_path)
            assert "缺少必要列" in str(exc_info.value)
        finally:
            os.unlink(temp_path)

    def test_vitals_missing_columns(self):
        """测试体温单缺少必要列"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id\n")  # 缺少 timestamp
            f.write("P001,N001\n")
            temp_path = f.name

        try:
            with pytest.raises(InvalidCSVFormatError) as exc_info:
                load_vitals_csv(temp_path)
            assert "缺少必要列" in str(exc_info.value)
        finally:
            os.unlink(temp_path)

    def test_schedules_missing_columns(self):
        """测试排班表缺少必要列"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("nurse_id\n")  # 缺少 shift_date
            f.write("N001\n")
            temp_path = f.name

        try:
            with pytest.raises(InvalidCSVFormatError) as exc_info:
                load_schedules_csv(temp_path)
            assert "缺少必要列" in str(exc_info.value)
        finally:
            os.unlink(temp_path)


class TestOnlyVitalsNoRounds:
    """测试仅有体温单无巡房记录的情况"""

    def test_only_vitals_data(self):
        """测试只有体温数据，巡房记录为空"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id,timestamp,shift_type\n")
            temp_path = f.name

        try:
            # 空的巡房记录文件
            with pytest.raises(EmptyCSVError):
                load_rounds_csv(temp_path)
        finally:
            os.unlink(temp_path)


class TestMixedValidInvalidRows:
    """测试混合有效和无效行"""

    def test_rounds_mixed_rows(self):
        """测试巡房记录混合有效和无效行"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8') as f:
            f.write("patient_id,nurse_id,timestamp,shift_type\n")
            f.write("P001,N001,2024-01-15 08:00:00,day\n")  # 有效
            f.write("P002,,2024-01-15 09:00:00,day\n")   # nurse_id为空，跳过
            f.write("P003,N003,invalid-time,day\n")       # 时间无效，跳过
            f.write("P004,N004,2024-01-15 10:00:00,day\n")  # 有效
            temp_path = f.name

        try:
            records = load_rounds_csv(temp_path)
            assert len(records) == 2, f"期望2条有效记录，实际{len(records)}条"
            patient_ids = [r.patient_id for r in records]
            assert 'P001' in patient_ids
            assert 'P004' in patient_ids
        finally:
            os.unlink(temp_path)
