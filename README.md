# 宏观与市场指标看板

中国与海外宏观、大类资产、A股情绪的交互式图表看板。纯静态站点，ECharts 已本地化，无需服务器。

**线上地址**：https://wzx-albert.github.io/Data-board/

## 页面与图表（8 页 / 38 卡）

| 页面 | 路由 | 卡片数 | 内容 |
|---|---|---|---|
| 中国宏观 | `#/cn-macro` | 6 | 重点经济数据热力表、近 6 期小多图、GDP 三大需求拉动、PMI 等 |
| 工业利润 | `#/industry` | 3 | 利润总量与正增长占比、利润明细、工业增加值分组热力表 |
| 中国通胀 | `#/inflation` | 9 | CPI / PPI 环比与同比热力表、分项走势、PPI 拉动瀑布 |
| 出口看板 | `#/export` | 7 | 产品×国别矩阵、分产品/分国别及交叉表、累计口径、全球地图 |
| 经济预测 | `#/forecast` | 2 | 2027 主要机构预测分布与明细表 |
| 海外宏观 | `#/overseas` | 1 | 美国 GDP 增速与结构 |
| 大类资产 | `#/assets` | 1 | 美国 10 年期国债收益率 |
| A股情绪 | `#/sentiment` | 9 | 量、价、资金、估值、风险溢价五维度 + 情绪温度 |

支持底部滑块缩放平移、图内滚轮缩放、右上角快捷区间切换；热力表支持月份与口径切换。

## 本地查看

双击 `index.html` 即可打开（数据已内联在 `data/*-data.js`）。

## 数据更新

需 Wind 终端开着，且使用带 duckdb 的解释器：

```bash
C:/Users/13220/.workbuddy/binaries/python/envs/default/Scripts/python.exe scripts/refresh.py
```

`refresh.py` 6 步串行：Wind 增量取数入 DuckDB → 重建各数据文件 → 冒烟测试。详见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。

## 数据来源与维护

全部宏观与市场数据取自 WindPy（`w.edb` / `w.wsd`），落地 DuckDB `data/board.duckdb`，再由脚本生成前端 JS；**不自动推送 GitHub**。

- 数据来源与代码清单：[docs/DATA-SOURCES.md](docs/DATA-SOURCES.md)
- 开发与维护：[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)
