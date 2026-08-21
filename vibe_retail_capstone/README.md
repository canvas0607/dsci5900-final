# 零售数据分析综合项目

本项目实现一套端到端零售数据处理流水线：

```text
CSV 原始数据 → 数据验证 → SQLite/SQL 数据提取
→ Python/Pandas 分析 → 列表与字典 → 图表及观察建议
```

## 运行项目

在 `vibe_retail_capstone` 目录中运行单文件演示版：

```bash
.venv/bin/python src/retail_pipeline_demo.py
```

该文件把 CSV 验证、SQLite/SQL、Pandas、列表与字典、三张图表和未来约一周的日率外推放在一个脚本中，便于从上到下讲解代码。所有展示代码均集中在该文件中。

运行结束后打开 `deliverables/results_preview.md`，即可在一个页面中查看门店构成表、成交稀疏表、外推表和分析图。所有生成图片统一保存在 `deliverables/charts/`。

## 输入数据

- `data/products.csv`：产品表
- `data/sales.csv`：销售表
- `data/stores.csv`：门店表

## 主要代码

- `sql/retail_analysis.sql`：多表连接、分组与关键绩效指标查询
- `src/retail_pipeline_demo.py`：包含全部分析和预测步骤的单文件课堂演示版

## 项目文档

- `deliverables/pipeline_flowchart.md`：Markdown + Mermaid 数据流水线流程图
- `deliverables/prompt_log.pdf`：正式提示词日志（本地生成，不提交 Git）
- `SUBMISSION_CHECKLIST.md`：作业要求与提交文件对照表
- `deliverables/final_report.md`：整合数据流水线、分析、图表和预测的完整中文报告

## 运行时输出

运行 `.venv/bin/python src/retail_pipeline_demo.py` 后，程序会重新生成：

- `deliverables/charts/*.png`
- `deliverables/forecast/forecast_next_7_days.csv`
- `deliverables/forecast/forecast_summary_by_product.csv`
- `deliverables/results_preview.md`

这些运行产物只保留在本地，并由 `.gitignore` 排除，不包含在代码提交中。

## 指标定义

- 销售额：`total_amount` 之和。
- 估算毛利润：`total_amount - cost_price × quantity`。
- 平均单笔销售额：每条销售记录的 `total_amount` 平均值；展示时必须同时给出交易数。
- 最大一笔占比：门店样本期内金额最大的一笔交易占该店总销售额的比例。
- 成交稀疏：样本期内有销售天数不超过 1 天的产品（含从未成交），表示成交稀疏，不是库存积压。

数据中没有当前库存量和客户编号，因此本项目不会声称已经发生实际库存积压，也不会进行客户层面的消费分析。

## 口径优化记录

当前样本只有 4 天、8 笔交易，且任意「产品 × 门店」最多出现一次。为避免把一次成交写成稳定需求或门店能力，演示脚本、SQL、预览页和报告已按下面三部分收紧口径。

### 1. 门店结论改为样本构成

- **原先问题：** 按销售额把芝加哥排第一，并暗示可复制该店经验；平均单笔销售额未并列样本量。
- **现行做法：** 门店字典增加最大一笔金额、产品和占比。芝加哥 2 笔中一笔无线耳机占该店销售额 67.3%。
- **图表：** `revenue_by_store.png` 改为按产品堆叠的构成图，柱下标注交易数和最大一笔占比。
- **HAVING：** 仍使用 `交易数 >= 2`，同时打印过滤前/后家数。本次为 3→3，并写明该过滤没有改变门店名单。
- **报告：** 删除“研究并复制芝加哥”的建议。销售额排名只解释为这 8 张小票落在哪家店。

### 2. 滞销改为样本期内成交稀疏

- **原先问题：** 用绝对件数 `< 3` 标记潜在滞销/积压，办公椅和台灯（即全部家具）会一起被打中；INNER JOIN 会漏掉从未成交的产品。
- **现行规则：** 有销售天数 ≤ 1（含从未成交）。标签统一为「样本期内成交稀疏」，不再写成库存积压。
- **实现：** SQL 与 Pandas 都对产品表做 `LEFT JOIN`，运行时核验两份名单一致。列表推导式保留，字段增加类别、有销售天数、零销天数、是否单日贡献全部销量。
- **当前命中：** 笔记本电脑充电器（1 天 5 件）、台灯（1 天 2 件）。办公椅虽为 2 件，但是两个日期、两家门店各 1 件，不与台灯归为同一类。
- **图表：** 产品图对稀疏 SKU 标注“（稀疏）”。

### 3. 预测改为间歇需求的日率外推

- **原先问题：** 把 7 个相同日率写成逐日预测；充电器一次大宗被摊成每天都会卖；先按日四舍五入再乘 7；建议优先补货。
- **现行做法：** 输出明确为「未来约一周的常数日率外推」。日 CSV 增加 `constant_daily_rate`。一周销量先汇总再四舍五入。
- **间歇需求字段：** 有销售天数、零销天数、是否单日贡献全部销量。下单口径给出整数点和区间（一周销量 ± 7×MAE，下限为 0）。
- **回测对照：** 训练期日均 MAE 为 1.20 件，全零预测 MAE 为 0.60 件。当前样本上全零更准，因此日率外推不能作为补货依据。
- **预览页：** `results_preview.md` 把门店构成表、成交稀疏表和外推表放在同一页，避免只看金额排序。
- **建议顺序：** 先声明 4 天不能决策；充电器需求未重复出现，不应把外推 10.21 件当成补货量。

相关实现见 `src/retail_pipeline_demo.py`、`sql/retail_analysis.sql` 和 `deliverables/final_report.md`。运行演示后可在 `deliverables/results_preview.md` 核对表格与图注。
