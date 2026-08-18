# 零售数据分析综合项目

本项目实现一套端到端零售数据处理流水线：

```text
CSV 原始数据 → 数据验证 → SQLite/SQL 数据提取
→ Python/Pandas 分析 → 列表与字典 → 图表及业务建议
```

## 运行项目

在 `vibe_retail_capstone` 目录中执行：

```bash
python src/retail_analysis.py
```

程序每次运行都会重新创建 `retail.db` 和全部生成文件。

## 输入数据

- `data/products.csv`：产品表
- `data/sales.csv`：销售表
- `data/stores.csv`：门店表

## 主要代码

- `sql/retail_analysis.sql`：多表连接、分组与关键绩效指标查询
- `src/retail_analysis.py`：数据验证、数据库创建、分析及图表生成

## 生成结果

- `deliverables/pipeline_flowchart.png`：数据流水线流程图
- `deliverables/charts/revenue_by_store.png`：各门店销售额
- `deliverables/charts/units_by_product.png`：各产品销售数量
- `deliverables/charts/category_revenue_profit.png`：各类别销售额与估算毛利润
- `deliverables/exports/*.csv`：SQL 查询结果
- `deliverables/structured_results.json`：列表和字典结构化结果
- `deliverables/analysis_report.md`：分析报告

## 指标定义

- 销售额：`total_amount` 之和。
- 估算毛利润：`total_amount - cost_price × quantity`。
- 平均单笔销售额：每条销售记录的 `total_amount` 平均值。
- 潜在滞销产品：样本期内销量低于 3 件的产品。

数据中没有当前库存量和客户编号，因此本项目不会声称已经发生实际库存积压，也不会进行客户层面的消费分析。
