"""
核心数据结构定义
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Dict, Any


@dataclass
class NursingRoundsRecord:
    """护理巡房记录"""
    patient_id: str
    nurse_id: str
    timestamp: datetime
    shift_type: str  # 'day' / 'night'

    def to_dict(self) -> Dict[str, Any]:
        return {
            "patient_id": self.patient_id,
            "nurse_id": self.nurse_id,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "shift_type": self.shift_type,
        }

    def __repr__(self) -> str:
        ts = self.timestamp.strftime("%Y-%m-%d %H:%M:%S") if self.timestamp else "N/A"
        return f"NursingRoundsRecord(patient={self.patient_id}, nurse={self.nurse_id}, time={ts}, shift={self.shift_type})"


@dataclass
class VitalSignsRecord:
    """体温单记录"""
    patient_id: str
    nurse_id: str
    timestamp: datetime
    temperature: Optional[float] = None  # 体温(°C)
    bp: Optional[str] = None  # 血压(如 "120/80")
    pulse: Optional[int] = None  # 脉搏(次/分)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "patient_id": self.patient_id,
            "nurse_id": self.nurse_id,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "temperature": self.temperature,
            "bp": self.bp,
            "pulse": self.pulse,
        }

    def __repr__(self) -> str:
        ts = self.timestamp.strftime("%Y-%m-%d %H:%M:%S") if self.timestamp else "N/A"
        return f"VitalSignsRecord(patient={self.patient_id}, nurse={self.nurse_id}, time={ts}, temp={self.temperature}, bp={self.bp}, pulse={self.pulse})"


@dataclass
class NurseSchedule:
    """护士排班表"""
    nurse_id: str
    shift_date: str  # 日期格式: YYYY-MM-DD
    shift_type: str  # 'day' / 'night'

    def to_dict(self) -> Dict[str, Any]:
        return {
            "nurse_id": self.nurse_id,
            "shift_date": self.shift_date,
            "shift_type": self.shift_type,
        }

    def __repr__(self) -> str:
        return f"NurseSchedule(nurse={self.nurse_id}, date={self.shift_date}, shift={self.shift_type})"


@dataclass
class ProxyFillerCase:
    """可疑代填案例"""
    case_type: str  # 'TIME_CONFLICT' / 'CONSECUTIVE_ABSENCE' / 'VITAL_CROSS_MISMATCH' / 'SCHEDULE_MISMATCH'
    patient_id: str
    nurse_id: str
    timestamp: Optional[datetime] = None
    description: str = ""
    severity: str = "MEDIUM"  # 'HIGH' / 'MEDIUM'

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_type": self.case_type,
            "patient_id": self.patient_id,
            "nurse_id": self.nurse_id,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "description": self.description,
            "severity": self.severity,
        }

    def __repr__(self) -> str:
        ts = self.timestamp.strftime("%Y-%m-%d %H:%M:%S") if self.timestamp else "N/A"
        return f"ProxyFillerCase(type={self.case_type}, patient={self.patient_id}, nurse={self.nurse_id}, time={ts}, severity={self.severity})"


@dataclass
class DataBundle:
    """数据打包器：汇总三个数据源"""
    rounds: list = field(default_factory=list)
    vitals: list = field(default_factory=list)
    schedules: list = field(default_factory=list)

    def __repr__(self) -> str:
        return f"DataBundle(rounds={len(self.rounds)}, vitals={len(self.vitals)}, schedules={len(self.schedules)})"
