# 数据来源与取数通道

全部取数统一走 **WindPy**（`w.edb` / `w.wsd`）→ `scripts/etl.py` → DuckDB `data/board.duckdb` → `scripts/refresh.py` 重建前端 JS。东财 HTTP、Wind Excel 插件公式已退出链路。

## WindPy 用法

前提：Wind 终端登录并保持运行，已完成「量化接口修复工具」的 Python 接口配置。

```python
import sys
sys.path.insert(0, r"D:\Wind\Wind.NET.Client\WindNET\x64")
from WindPy import w
w.start()                       # ErrorCode == 0 即连通；-2 表示本地量化 API 服务未起
r = w.edb("G0001791", "2011-03-31", "2026-09-30", "Fill=Previous")
# r.ErrorCode == 0 成功；r.Times 是期数序列，r.Data[0] 是值
```

批量实测：`w.edb` 多代码 ✅；`w.wsd` 单代码多字段 ✅；`w.wsd` 多代码多字段 ❌（-40522018），须按字段分组。每批 60 个代码。G=国际宏观、M=中国宏观、S=利率/中债。

## 数据域清单

| 数据域 | DB 指标前缀 | 代码单一信息源 | 主要来源 / 口径 | 宽表视图 |
|---|---|---|---|---|
| GDP 与拉动 | `gdp.*` | `metric_catalog.json` | Wind EDB（中国 `M0039354`，美国 `G0000002` 等）；三大需求拉动 `M6001137/38/39`；季度以 DB 为单一源 | `v_gdp` 等 |
| PMI | `pmi.*` | `metric_catalog.json` | Wind EDB | `v_pmi` |
| A股情绪原始 | `wind.*` / `bond.y10` / `margin.*` / `active.*` / `sw2.*` / `ma60.*` | `metric_catalog.json`、`sw2_codes.json` | 万得全A `881001.WI` WSD；中债曲线 `S0059744/49/24`；两融 `M0075990/5987`；主动买入 `M0062050`；换手率 EDB `Y0136582`（不用 WSD `turn`，滞后一日）；124 个申万二级行业指数 | `v_sentiment` 等 |
| A股情绪派生 | `sent.*`（19 项：9 值 + 9 分位 + 温度） | — | `build_sentiment.py` 全量重算分位后写回；中债 T+1 致 ERP 次日补全 | `v_sentiment` |
| 10Y 美债 | `us10y.yield` | `metric_catalog.json` | Wind EDB `G0000891`（美国财政部口径，%），全量起点 2010-01-01 | `v_us10y` |
| 工业利润 | `industry.<key>.yoy/.amt`（41 行业 + 总量） | `industry_codes.json` | Wind EDB（总量 `M0000557`）；石油加工 `industry.oil_proc.yoy` 2025-05 官方停更 | `v_industry_profit` 等 |
| 工业企业收入 | `industry.rev.total` / `industry.rev.<key>`（42 项） | `industry_rev_codes.json` | Wind EDB，亿元，月度累计（1 月不单独发布），`import_industry_rev.py` 入库，4,536 点与 Excel 0 差异 | `中国工业企业收入` |
| 工业增加值 | `iva.<key>.mom` / `iva.<key>.cum`（82 项） | `industry_va_codes.json` | 《Wind数据源/中国工业.xlsx》Wind EDB，41 行业 × 当月/累计同比，天然不含 1 月、2 月当月为空；`import_industry_va.py` 全量 17,752 点与 Excel 0 差异 | `中国工业增加值当月同比` / `中国工业增加值累计同比` |
| CPI | `cpi.<key>.yoy/.mom`（88 项） | `cpi_codes.json` | Wind EDB，44 项（总体/核心/食品/八大类及细项）× 同比/环比，`import_cpi.py` 注册，22,705 点与 Excel 0 差异 | `中国CPI同比` / `中国CPI环比` |
| PPI | `ppi.<key>.yoy/.mom`（84 项） | `ppi_codes.json` | Wind EDB，总体 + 41 行业 × 同比/环比；行业环比 Wind 返回「上月=100」指数，`val_offset=-100` 换算为 %（总体 `M0049160` 本身即 %，`mom_offset=0`）；18,699 点 + 总体 661 点与 Excel 0 差异 | `中国PPI同比` / `中国PPI环比` |
| 月度中国经济 | `cn.*`（23 项新增）+ 3 项已有 | `china_macro_codes.json` | 《Wind数据源/中国经济.xlsx》26 个唯一代码；CPI/PPI/工业利润 3 项已在 DB 逐点 0 差异；`import_china_macro.py` 入库 268 点 | `中国经济月度` |
| 出口 | — | `export_raw_basic.json`、`export_country_map.json` | `extract_export_basic.py` 提取底稿 → `build_export.py` 生成 `export-data.js` | — |
| 经济预测 | —（静态快照，不入 DB） | `forecast_2027.json` | 《经济预测.xlsx》sheet `2027E` → `build_forecast.py`；泰康宏观整列排除，中位数取原表 D 列 | — |

## 新增数据域命令模板

```bash
python scripts/import_<域>.py             # 注册元数据与取数规格（幂等）
python scripts/etl.py --metric "<前缀>*" --full   # 首次全量
python scripts/create_views.py            # 建中文宽表视图
```

日常增量由 `python scripts/refresh.py` 统一调度，无需单独跑各域命令。

## 待补数据

| 指标 | 想用的源 | 当前状态 |
|---|---|---|
| 上涨 / 下跌家数（日频历史） | Wind EDB 涨跌家数 | 待补：需确认 EDB 代码，WindPy 已可用 |

## 检索经验

- Wind EDB 的中文正式名是「GDP环比拉动率」，不要用英文名直译去搜。
- 万得全A `881001.WI` 字段：`mkt_cap_ard` = **总市值**（含 B/H 股，全股本 × A股价）；`mkt_cap_ashare` = **流通市值**（A股口径，不含限售股）。`mkt_cap` / `total_mv` / `mkt_cap_float` 对指数均返回空，流通市值必须用 `mkt_cap_ashare`。
- 指数没有 `up_num` / `down_num` / `rise_num` 之类字段，家数只能在 EDB 或逐日板块统计里拿。
- 中债收益率曲线 Wind 代码不带后缀：`S0059749`（10Y）、`S0059744`（1Y）、`S0059724`（AA+ 3 年中票）；加 `.IB` / `.WI` 反而取不到。
