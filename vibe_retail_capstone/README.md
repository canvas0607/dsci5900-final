# 零售数据分析综合项目

本项目实现一套端到端零售数据处理流水线：

```text
CSV 原始数据 → 数据验证 → SQLite/SQL 数据提取
→ Python/Pandas 分析 → 列表与字典 → 图表及业务建议
```

## 运行项目

在 `vibe_retail_capstone` 目录中运行单文件演示版：

```bash
.venv/bin/python deliverables/03_analysis.py
```

该文件把 CSV 验证、SQLite/SQL、Pandas、列表与字典、低需求风险预警图和未来 7 天预测放在一个脚本中，便于从上到下讲解代码。所有展示代码均集中在该文件中。

运行结束后打开 `deliverables/results_preview.md`，即可在一个页面中查看全部分析图和销售预测图。所有生成图片统一保存在 `deliverables/charts/`。

## 输入数据

- `data/products.csv`：产品表
- `data/sales.csv`：销售表
- `data/stores.csv`：门店表

## 主要代码

- `sql/retail_analysis.sql`：多表连接、分组与关键绩效指标查询
- `deliverables/03_analysis.py`：包含全部分析和预测步骤的单文件课堂演示版

## 项目文档

- `deliverables/pipeline_flowchart.md`：Markdown + Mermaid 数据流水线流程图
- `deliverables/prompt_log.pdf`：正式提示词日志（本地生成，不提交 Git）
- `SUBMISSION_CHECKLIST.md`：作业要求与提交文件对照表
- `deliverables/final_report.md`：整合数据流水线、分析、图表和预测的完整中文报告

## 运行时输出

运行 `.venv/bin/python deliverables/03_analysis.py` 后，程序会重新生成：

- `deliverables/charts/*.png`
- `deliverables/forecast/forecast_next_7_days.csv`
- `deliverables/forecast/forecast_summary_by_product.csv`
- `deliverables/results_preview.md`

`deliverables/charts/*.png` 需要随项目提交；预测 CSV 和预览页属于可再生运行产物，由 `.gitignore` 排除。

## 指标定义

- 销售额：`total_amount` 之和。
- 估算毛利润：`total_amount - cost_price × quantity`。
- 平均单笔销售额：每条销售记录的 `total_amount` 平均值。
- 潜在滞销产品：样本期内销量低于 3 件的产品。

数据中没有当前库存量和客户编号，因此本项目不会声称已经发生实际库存积压，也不会进行客户层面的消费分析。
