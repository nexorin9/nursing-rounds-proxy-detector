"""
配置管理 - 护理巡房代填检测器
支持 YAML 配置文件加载和保存，所有规则阈值可配置化
"""

import os
from typing import Dict, Optional
import yaml


# 默认配置
DEFAULT_CONFIG = {
    'threshold_minutes': 5,              # 规则1：时间冲突阈值（分钟）
    'consecutive_days': 3,               # 规则2：连续未巡房天数阈值
    'cross_check_window_minutes': 30,     # 规则3：体温-巡房交叉检测时间窗口（分钟）
    'night_shift_start_hour': 23,         # 规则4：夜班开始时间（小时）
    'night_shift_end_hour': 6,            # 规则4：夜班结束时间（小时）
    'frequency_threshold_ratio': 0.5,     # 规则2：巡房频率低于平均值的比例阈值
}


def load_config(path: str) -> Dict:
    """
    从 YAML 文件加载配置

    Args:
        path: 配置文件路径

    Returns:
        配置字典

    Raises:
        FileNotFoundError: 配置文件不存在
        yaml.YAMLError: YAML 解析错误
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"配置文件不存在: {path}")

    with open(path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)

    if config is None:
        config = {}

    # 合并默认配置，确保所有键都存在
    merged_config = DEFAULT_CONFIG.copy()
    merged_config.update(config)

    return merged_config


def save_default_config(path: str) -> None:
    """
    保存默认配置到 YAML 文件

    Args:
        path: 配置文件路径
    """
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    with open(path, 'w', encoding='utf-8') as f:
        yaml.dump(DEFAULT_CONFIG, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


def get_config_path(config_path: Optional[str], base_dir: Optional[str] = None) -> str:
    """
    获取配置文件路径

    Args:
        config_path: 显式指定的配置文件路径
        base_dir: 基础目录（用于相对路径解析）

    Returns:
        配置文件绝对路径
    """
    if config_path:
        if os.path.isabs(config_path):
            return config_path
        else:
            base = base_dir or os.getcwd()
            return os.path.abspath(os.path.join(base, config_path))
    else:
        # 默认查找项目根目录下的 config.yaml
        base = base_dir or os.getcwd()
        default_path = os.path.join(base, 'config.yaml')
        if os.path.exists(default_path):
            return default_path
        return os.path.join(base, 'config.yaml')


def validate_config(config: Dict) -> bool:
    """
    验证配置参数的有效性

    Args:
        config: 配置字典

    Returns:
        是否有效
    """
    # threshold_minutes 必须是正整数
    if 'threshold_minutes' in config:
        if not isinstance(config['threshold_minutes'], int) or config['threshold_minutes'] <= 0:
            raise ValueError("threshold_minutes 必须是正整数")

    # consecutive_days 必须是正整数
    if 'consecutive_days' in config:
        if not isinstance(config['consecutive_days'], int) or config['consecutive_days'] <= 0:
            raise ValueError("consecutive_days 必须是正整数")

    # cross_check_window_minutes 必须是正整数
    if 'cross_check_window_minutes' in config:
        if not isinstance(config['cross_check_window_minutes'], int) or config['cross_check_window_minutes'] <= 0:
            raise ValueError("cross_check_window_minutes 必须是正整数")

    return True


if __name__ == '__main__':
    import sys

    print("=== 配置管理 Dry-run 测试 ===\n")

    # 测试保存默认配置
    default_config_path = 'config.yaml'
    print(f"保存默认配置到: {default_config_path}")
    save_default_config(default_config_path)
    print("默认配置已保存")

    # 测试加载配置
    print(f"\n加载配置从: {default_config_path}")
    loaded_config = load_config(default_config_path)
    print(f"加载的配置: {loaded_config}")

    # 测试验证
    print("\n验证配置有效性:")
    try:
        validate_config(loaded_config)
        print("  配置有效")
    except ValueError as e:
        print(f"  配置无效: {e}")

    print("\n=== 测试完成 ===")
