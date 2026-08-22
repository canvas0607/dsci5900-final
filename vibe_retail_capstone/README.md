# 零售数据分析综合项目

本项目实现一套端到端零售数据处理流水线：

```text
CSV 原始数据 → 数据验证 → SQLite/SQL 数据提取
→ Python/Pandas 分析 → 列表与字典 → 图表及业务建议
```

## 运行项目

在 `vibe_retail_capstone` 目录中运行单文件演示版：

```bash
.venv/bin/python src/retail_pipeline_demo.py
```

该文件把 CSV 验证、SQLite/SQL、Pandas、列表与字典、库存预警图和未来 7 天预测放在一个脚本中，便于从上到下讲解代码。所有展示代码均集中在该文件中。

运行结束后打开 `deliverables/results_preview.md`，即可在一个页面中查看全部分析图和销售预测图。所有生成图片统一保存在 `deliverables/charts/`。

## 输入数据

- `data/products.csv`：产品表
- `data/sales.csv`：销售表
- `data/stores.csv`：门店表
- `data/inventory.csv`：同一统计期末的门店产品库存快照（项目样本数据）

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

预测流程还会比较未来 7 天预测销量与当前库存，生成库存紧张及最低备货量预警图。最低备货量未包含安全库存和补货提前期。

这些运行产物只保留在本地，并由 `.gitignore` 排除，不包含在代码提交中。

## 指标定义

- 销售额：`total_amount` 之和。
- 估算毛利润：`total_amount - cost_price × quantity`。
- 平均单笔销售额：每条销售记录的 `total_amount` 平均值。
- 潜在滞销产品：样本期内销量低于 3 件的产品。
- 库存积压警告：同期库销比（当前库存 ÷ 同期销量）大于 3。

库存快照与销售数据假设属于同一统计期；库销比阈值用于教学型风险筛查。数据没有客户编号，因此不进行客户层面的消费分析。
