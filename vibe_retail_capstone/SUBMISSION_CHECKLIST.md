# 项目提交清单

## 1. 逻辑方案

- 主要文件：`deliverables/pipeline_flowchart.md`
- 格式：Markdown + Mermaid 流程图
- 如需图像版，可将 Mermaid 流程图导出为 PNG/PDF。
- 内容：原始 CSV → 数据验证 → SQLite/SQL 提取 → Python/Pandas 分析 → 列表与字典 → 最终输出

## 2. SQL 查询文件

- 文件：`sql/retail_analysis.sql`
- 格式：SQL
- 内容：五条带注释的查询，包括三表连接、门店指标、类别指标、`GROUP BY`、`HAVING` 和成交稀疏（有销售天数）筛选

## 3. Python 代码文件

- 文件：`deliverables/03_analysis.py`
- 格式：Python
- 内容：单文件完成数据验证、SQLite/SQL、Pandas 操作、列表与字典、图表生成、回测和未来 7 天预测，适合课堂现场演示

## 4. 可视化成果

- 运行 `.venv/bin/python deliverables/03_analysis.py` 后生成门店销售额、产品销量、低需求风险和未来 7 天预测图。

图表均以 Pandas 清理、连接或聚合后的 DataFrame 为绘图数据。所有最终 PNG 图片保存在 `deliverables/charts/`，并随项目提交。

## 5. 提示词日志（可选）

- 文件：`deliverables/prompt_log.pdf`
- 格式：PDF
- 内容：SQL/Python 原始提示词、AI 代码问题、人工修改、伪代码转换及验证证据
- Git 状态：本地生成文件，由 `.gitignore` 排除，不提交到代码仓库
