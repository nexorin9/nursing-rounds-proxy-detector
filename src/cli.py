"""
CLI命令行接口 - 护理巡房代填检测器
提供 analyze、config、serve 命令
"""

import sys
import os
import logging
from typing import Optional

import click

# 添加项目根目录到 Python 路径，确保可以导入 src 模块
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.data_loader import (
    load_rounds_csv,
    load_vitals_csv,
    load_schedules_csv,
    DataLoadError,
    EmptyCSVError,
    CSVEncodingError,
    InvalidCSVFormatError,
)
from src.engine import ProxyFillerEngine
from src.output import format_ledger_cli, format_ledger_json, export_csv, summary_text
from src.config import load_config, get_config_path, DEFAULT_CONFIG


__version__ = '1.0.0'

# 配置日志记录器
logger = logging.getLogger(__name__)


def setup_logging(verbose: bool = False):
    """
    配置日志记录

    Args:
        verbose: 是否启用 DEBUG 级别（默认 INFO）
    """
    level = logging.DEBUG if verbose else logging.INFO
    # 日志输出到 stderr，不影响结构化输出（CSV/JSON）
    logging.basicConfig(
        level=level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
        stream=sys.stderr
    )
    logger.debug("调试日志已启用" if verbose else "日志记录已配置（INFO级别）")


@click.group()
@click.version_option(version=__version__, prog_name='nursing-rounds-proxy-detector')
def cli():
    """
    护理巡房代填检测器

    检测夜间巡房记录中「连续未巡房但体温正常」等可疑代填模式，
    输出Ledger式清单供护理部和医务科核查整改。
    """
    pass


@cli.command()
@click.option('--rounds', '-r', required=True, help='巡房记录CSV文件路径')
@click.option('--vitals', '-v', required=True, help='体温单CSV文件路径')
@click.option('--schedules', '-s', required=True, help='排班表CSV文件路径')
@click.option('--output', '-o', default=None, help='输出文件路径（可选）')
@click.option('--format', '-f', 'output_format', type=click.Choice(['table', 'json', 'csv']), default='table', help='输出格式：table（默认）/ json / csv')
@click.option('--config', '-c', default=None, help='配置文件路径（可选，默认使用 config.yaml）')
@click.option('--min-severity', default=None, type=click.Choice(['HIGH', 'MEDIUM']), help='仅显示指定严重程度及以上的案例')
@click.option('--case-type', multiple=True, type=str, help='仅显示指定类型的案例（可多次指定）')
@click.option('--verbose', is_flag=True, help='启用调试日志（DEBUG级别）')
def analyze(rounds, vitals, schedules, output, output_format, config, min_severity, case_type, verbose):
    """
    分析护理巡房记录，检测可疑代填模式

    示例：

      python -m src.cli analyze --rounds data/rounds.csv --vitals data/vitals.csv --schedules data/schedules.csv

      python -m src.cli analyze -r rounds.csv -v vitals.csv -s schedules.csv --format json

      python -m src.cli analyze -r rounds.csv -v vitals.csv -s schedules.csv --output result.csv --format csv
    """
    # 配置日志
    setup_logging(verbose)

    try:
        # 加载配置
        if config:
            config_path = get_config_path(config)
            try:
                cfg = load_config(config_path)
                logger.info(f"已加载配置文件: {config_path}")
            except FileNotFoundError:
                click.echo(f"警告：配置文件不存在，使用默认配置: {config_path}", err=True)
                cfg = DEFAULT_CONFIG.copy()
        else:
            cfg = DEFAULT_CONFIG.copy()
            logger.debug("使用默认配置")

        # 检查输入文件
        errors = []
        if not os.path.exists(rounds):
            errors.append(f"巡房记录文件不存在: {rounds}")
        if not os.path.exists(vitals):
            errors.append(f"体温单文件不存在: {vitals}")
        if not os.path.exists(schedules):
            errors.append(f"排班表文件不存在: {schedules}")

        if errors:
            for err in errors:
                click.echo(f"错误: {err}", err=True)
            sys.exit(1)

        # 加载数据
        try:
            rounds_data = load_rounds_csv(rounds)
            vitals_data = load_vitals_csv(vitals)
            schedules_data = load_schedules_csv(schedules)
            logger.info(f"数据加载完成: 巡房记录 {len(rounds_data)} 条, 体温记录 {len(vitals_data)} 条, 排班记录 {len(schedules_data)} 条")
        except CSVEncodingError as e:
            click.echo(f"错误: {e}", err=True)
            sys.exit(1)
        except InvalidCSVFormatError as e:
            click.echo(f"错误: {e}", err=True)
            sys.exit(1)
        except EmptyCSVError as e:
            click.echo(f"错误: {e}", err=True)
            sys.exit(1)
        except Exception as e:
            click.echo(f"错误: 数据加载失败（未知错误）: {e}", err=True)
            sys.exit(1)

        # 检查数据是否为空
        if not rounds_data:
            click.echo("错误: 巡房记录为空，请检查文件内容", err=True)
            sys.exit(1)

        click.echo(f"已加载数据: 巡房记录 {len(rounds_data)} 条, 体温记录 {len(vitals_data)} 条, 排班记录 {len(schedules_data)} 条")

        # 运行分析
        logger.info("开始执行规则引擎")
        engine = ProxyFillerEngine(config=cfg)
        all_cases = engine.run(rounds_data, vitals_data, schedules_data)
        logger.info(f"分析完成，共检测到 {len(all_cases)} 条可疑案例")

        # 过滤
        if min_severity or case_type:
            filtered_cases = engine.filter(
                all_cases,
                min_severity=min_severity,
                case_types=list(case_type) if case_type else None
            )
        else:
            filtered_cases = all_cases

        # 输出结果
        if output_format == 'json':
            result = format_ledger_json(filtered_cases)
            if output:
                with open(output, 'w', encoding='utf-8') as f:
                    f.write(result)
                click.echo(f"结果已保存到: {output}")
            else:
                click.echo(result)
        elif output_format == 'csv':
            if not filtered_cases:
                click.echo("未检测到可疑案例，无需导出。")
            else:
                if output:
                    export_csv(filtered_cases, output)
                    click.echo(f"结果已导出到: {output}")
                else:
                    click.echo("错误: CSV格式需要指定输出文件路径 (--output)", err=True)
                    sys.exit(1)
        else:  # table format
            # 输出汇总
            summary = engine.summary(filtered_cases)
            click.echo(summary_text(summary))
            click.echo()
            # 输出案例列表
            click.echo(format_ledger_cli(filtered_cases))

            # 如果有输出文件，也导出CSV
            if output:
                export_csv(filtered_cases, output)
                click.echo(f"\n结果已同步导出到: {output}")

    except Exception as e:
        click.echo(f"错误: {e}", err=True)
        sys.exit(1)


@cli.command()
@click.option('--key', '-k', help='要设置的配置键名')
@click.option('--value', '-v', help='配置值')
@click.option('--export', '-e', is_flag=True, help='导出默认配置模板到 config.yaml.example')
def config(key, value, export):
    """
    查看和修改配置

    示例：

      python -m src.cli config                    # 查看当前配置

      python -m src.cli config --key threshold_minutes --value 10   # 设置阈值

      python -m src.cli config --export          # 导出默认配置模板
    """
    if export:
        config_path = 'config.yaml.example'
        import yaml
        with open(config_path, 'w', encoding='utf-8') as f:
            yaml.dump(DEFAULT_CONFIG, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
        click.echo(f"默认配置模板已导出到: {config_path}")
        return

    # 加载或使用默认配置
    config_path = get_config_path(None)
    if os.path.exists(config_path):
        try:
            cfg = load_config(config_path)
        except Exception:
            cfg = DEFAULT_CONFIG.copy()
    else:
        cfg = DEFAULT_CONFIG.copy()

    if key:
        if key not in cfg:
            click.echo(f"错误: 未知配置键: {key}", err=True)
            click.echo(f"可用键: {', '.join(DEFAULT_CONFIG.keys())}", err=True)
            sys.exit(1)

        if value is None:
            click.echo(f"{key} = {cfg[key]}")
        else:
            # 类型转换
            old_value = cfg[key]
            if isinstance(old_value, int):
                try:
                    cfg[key] = int(value)
                except ValueError:
                    click.echo(f"错误: {key} 需要整数类型", err=True)
                    sys.exit(1)
            elif isinstance(old_value, float):
                try:
                    cfg[key] = float(value)
                except ValueError:
                    click.echo(f"错误: {key} 需要数值类型", err=True)
                    sys.exit(1)
            else:
                cfg[key] = value

            # 保存配置
            import yaml
            with open(config_path, 'w', encoding='utf-8') as f:
                yaml.dump(cfg, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
            click.echo(f"已设置 {key}: {old_value} -> {cfg[key]}")
    else:
        # 显示当前配置
        click.echo("当前配置:")
        for k, v in cfg.items():
            click.echo(f"  {k} = {v}")


@cli.command()
@click.option('--host', default='127.0.0.1', help='服务地址（默认: 127.0.0.1）')
@click.option('--port', default=8765, type=int, help='服务端口（默认: 8765）')
def serve(host, port):
    """
    启动Web服务

    示例：

      python -m src.cli serve

      python -m src.cli serve --host 0.0.0.0 --port 8080
    """
    click.echo(f"启动Web服务: http://{host}:{port}")
    click.echo("按 Ctrl+C 停止服务")

    try:
        from app import app
        app.run(host=host, port=port, debug=True)
    except ImportError:
        click.echo("错误: 无法导入 app.py，请确保项目根目录存在 app.py", err=True)
        click.echo("提示: 先完成 Flask API 路由和 Web 前端实现", err=True)
        sys.exit(1)
    except Exception as e:
        click.echo(f"错误: 服务启动失败: {e}", err=True)
        sys.exit(1)


if __name__ == '__main__':
    cli()