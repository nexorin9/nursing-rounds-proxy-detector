# 护理巡房代填检测器

护理巡房代填检测器——检测夜间巡房记录中「连续未巡房但体温正常」等可疑代填模式，输出Ledger式清单供护理部和医务科核查整改。纯规则引擎，无LLM幻觉风险。

## 项目背景

护理巡房是病房管理的基本工作，但偶有护士因休息、换班等原因出现代填巡房记录的情况。传统的检查方式依赖人工对比台账，效率低且容易遗漏。本工具通过纯规则引擎自动检测常见代填模式，输出标准化的核查清单。

## 核心功能

- **规则1 - 时间冲突检测**：同一护士5分钟内巡房多个不同患者（物理上不可能）
- **规则2 - 连续未巡房检测**：患者体温正常但连续N天无巡房记录
- **规则3 - 体温-巡房交叉检测**：体温单与巡房记录护士身份不匹配
- **规则4 - 排班不符检测**：巡房记录时间与护士实际排班不符

## 架构

```
数据加载器 (data_loader.py)
    ↓
规则引擎 (engine.py)
    ├── Rule1: 时间冲突检测
    ├── Rule2: 连续未巡房检测
    ├── Rule3: 体温-巡房交叉检测
    └── Rule4: 排班不符检测
    ↓
输出格式化器 (output.py)
    ↓
CLI / Flask API / Web界面
```

## 技术栈

- **Python 3.10+** + pandas（数据处理）
- **Click**（CLI命令行）
- **Flask**（Web服务）

## 安装

```bash
pip install -r requirements.txt
```

## 使用方法

### CLI分析

```bash
# 分析样例数据
python -m src.cli analyze \
  --rounds data/sample_rounds.csv \
  --vitals data/sample_vitals.csv \
  --schedules data/sample_schedules.csv

# 指定输出格式
python -m src.cli analyze \
  --rounds data/sample_rounds.csv \
  --vitals data/sample_vitals.csv \
  --schedules data/sample_schedules.csv \
  --format json

# 导出CSV
python -m src.cli analyze \
  --rounds data/sample_rounds.csv \
  --vitals data/sample_vitals.csv \
  --schedules data/sample_schedules.csv \
  --output result.csv \
  --format csv
```

### 配置文件

```bash
# 查看当前配置
python -m src.cli config show

# 导出默认配置模板
python -m src.cli config export

# 修改阈值
python -m src.cli config set threshold_minutes 10
```

### Web服务

```bash
# 启动Web服务（默认端口8765）
python -m src.cli serve

# 指定端口
python -m src.cli serve --port 8080
```

访问 http://localhost:8765 查看Web界面。

### Docker部署

```bash
# 构建镜像
docker build -t nursing-rounds-proxy-detector .

# 运行容器（默认端口8765）
docker run -p 8765:8765 nursing-rounds-proxy-detector

# 运行容器并挂载本地数据目录（使用本地CSV文件）
docker run -p 8765:8765 -v $(pwd)/data:/app/data nursing-rounds-proxy-detector

# 指定端口运行
docker run -p 8080:8765 nursing-rounds-proxy-detector --port 8765

# 后台运行
docker run -d -p 8765:8765 --name nursing-proxy-detector nursing-rounds-proxy-detector
```

访问 http://localhost:8765 查看Web界面（若使用默认端口映射）。

### API调用

```bash
# 分析数据
curl -X POST http://localhost:8765/api/analyze \
  -F "rounds=@data/sample_rounds.csv" \
  -F "vitals=@data/sample_vitals.csv" \
  -F "schedules=@data/sample_schedules.csv"

# 获取高危案例
curl "http://localhost:8765/api/cases?min_severity=HIGH"

# 获取统计汇总
curl http://localhost:8765/api/summary
```

## 输出格式

### Ledger清单字段说明

| 字段 | 说明 |
|------|------|
| 序号 | 案例编号 |
| 类型 | 代填类型（TIME_CONFLICT/CONSECUTIVE_ABSENCE/VITAL_CROSS_MISMATCH/SCHEDULE_MISMATCH） |
| 患者ID | 患者 identifier |
| 护士ID | 当班护士 identifier |
| 时间戳 | 异常发生时间 |
| 描述 | 详细说明 |
| 严重程度 | HIGH（高危）/ MEDIUM（中危） |

### 严重程度说明

- **HIGH（高危）**：明确违反工作规范的代填行为
- **MEDIUM（中危）**：存在异常但需人工进一步核实

## 数据格式

### 巡房记录 CSV (rounds)

| 字段 | 类型 | 说明 |
|------|------|------|
| patient_id | string | 患者ID |
| nurse_id | string | 护士ID |
| timestamp | datetime | 巡房时间 |
| shift_type | string | 班次（day/night） |

### 体温单 CSV (vitals)

| 字段 | 类型 | 说明 |
|------|------|------|
| patient_id | string | 患者ID |
| nurse_id | string | 填写护士ID |
| timestamp | datetime | 记录时间 |
| temperature | float | 体温 |
| bp | string | 血压 |
| pulse | int | 脉搏 |

### 排班表 CSV (schedules)

| 字段 | 类型 | 说明 |
|------|------|------|
| nurse_id | string | 护士ID |
| shift_date | date | 值班日期 |
| shift_type | string | 班次（day/night） |

## 配置文件

**首次使用**：请先将配置文件模板复制为本地配置

```bash
cp config.yaml.example config.yaml
```

配置文件 `config.yaml` 包含以下参数：

```yaml
threshold_minutes: 5  # 规则1：时间冲突阈值（分钟）
consecutive_days: 3   # 规则2：连续未巡房天数阈值
cross_check_window_minutes: 30  # 规则3：体温-巡房交叉检测时间窗口（分钟）
night_shift_start_hour: 23  # 规则4：夜班开始时间（小时）
night_shift_end_hour: 6     # 规则4：夜班结束时间（小时）
frequency_threshold_ratio: 0.5  # 规则2：巡房频率异常阈值
```

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8qaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |
