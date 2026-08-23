# 流水线方案 — 第 8 组

项目： 优化零售库存 & 销售表现
成员： 胡智强, 张登强, 杨建, 刘小二

| 姓名 | 角色 / 贡献 |
| :--- | :--- |
| 胡智强 | 负责项目搭建，根据需求实现代码。 |
| 张登强 | 负责 AI 提示词日志。 |
| 杨建 | 负责项目需求优化：小样本口径收缩，分析门店构成；滞销改为成交稀疏，预测采用日率外推。 |
| 刘小二 | 负责输出逻辑方案，核对检查点。 |

# 交付成果汇总表

| 序号 | 交付内容 | 文件格式 |
| :---: | --- | --- |
| 1 | 逻辑方案 / 流程图 | 01_pipeline_plan.pdf |
| 2 | SQL 查询脚本 | 02_queries.sql |
| 3 | Python 分析代码 | 03_analysis.py          |
| 4 | 可视化图表 | deliverables/charts/ |
| 5 | AI 提示词日志 | 04_prompt_log.pdf         |
| 6 | 代码附件 | https://github.com/canvas0607/dsci5900-final |

## 1. 业务问题

1. 哪些产品的销量最高 / 最低？
2. 哪家门店创造的营收、毛利润最高？
3. 哪些产品存在库存积压风险（销量过低，潜在滞销）？
4. 基于历史销售数据，预测未来 7 天产品销量，识别需要重点补货的商品。
5. 对比不同门店交易规模、平均客单价，定位经营表现差异。

## 2. 数据流水线流程图

```mermaid
flowchart LR
    A["原始 CSV 数据表<br/>产品表 · 销售表 · 门店表"]
    B["数据验证<br/>字段类型 · 主键 · 外键 · 销售金额"]
    C["SQLite 数据库<br/>建立关系表并导入数据"]
    D["SQL 数据提取<br/>JOIN · GROUP BY · HAVING"]
    E["Python / Pandas 分析<br/>筛选 · 排序 · 分组 · 聚合"]
    F["列表与字典<br/>产品销量 · 门店指标 · 风险标记"]
    G["最终输出<br/>CSV · 图表 · 分析报告 · 业务建议"]

    A --> B --> C --> D --> E --> F --> G

    classDef source fill:#E3F2FD,stroke:#455A64,color:#172033,stroke-width:1.5px;
    classDef validate fill:#E8F5E9,stroke:#455A64,color:#172033,stroke-width:1.5px;
    classDef sql fill:#FFF3E0,stroke:#455A64,color:#172033,stroke-width:1.5px;
    classDef python fill:#F3E5F5,stroke:#455A64,color:#172033,stroke-width:1.5px;
    classDef structure fill:#E0F2F1,stroke:#455A64,color:#172033,stroke-width:1.5px;
    classDef output fill:#FFFDE7,stroke:#455A64,color:#172033,stroke-width:1.5px;

    class A source;
    class B validate;
    class C,D sql;
    class E python;
    class F structure;
    class G output;
```

流程说明

1. 从产品表、销售表和门店表读取原始 CSV 数据。
2. 验证字段、主键、外键、缺失值和销售金额。
3. 将验证后的数据写入 SQLite 关系数据库。
4. 使用 SQL 连接数据表，并通过 `GROUP BY` 和 `HAVING` 提取关键绩效指标。
5. 将 SQL 查询结果导入 Pandas，完成筛选、排序、分组和聚合。
6. 使用字典保存产品销量，使用字典列表保存门店指标和潜在滞销产品。
7. 输出清理后的 CSV、专业图表、分析报告和库存优化建议。

## 3. 伪代码架构方案

```mermaid
flowchart TD
    A["原始 CSV 数据<br/>产品表 · 销售表 · 门店表"]
    B["数据质量检查<br/>字段 · 缺失值 · 主键 · 外键 · 金额"]
    C["SQLite 数据库<br/>建立关系表并导入数据"]
    D["SQL 提取<br/>JOIN · GROUP BY · HAVING"]
    E["清理后的销售明细与 KPI 数据"]

    A --> B --> C --> D --> E
    E --> F["Pandas 描述性分析<br/>筛选 · 排序 · 分组 · 聚合"]
    F --> G["列表与字典<br/>产品销量 · 门店指标 · 风险标记"]
    G --> H["描述性分析输出<br/>CSV · 图表 · 业务建议"]

    E --> I["建立完整日期序列<br/>补齐产品零销量日期"]
    I --> J["基线模型<br/>全期日均值 + 最近 3 日均值"]
    J --> K["一步回测<br/>前三天预测第四天"]
    K --> L["未来 7 天预测<br/>产品销量与销售额"]
    L --> M["预测输出<br/>CSV · 图表 · 方法与限制"]

    classDef source fill:#E3F2FD,stroke:#455A64,color:#172033;
    classDef sql fill:#FFF3E0,stroke:#455A64,color:#172033;
    classDef analysis fill:#E8F5E9,stroke:#455A64,color:#172033;
    classDef forecast fill:#F3E5F5,stroke:#455A64,color:#172033;
    classDef output fill:#FFFDE7,stroke:#455A64,color:#172033;

    class A,B source;
    class C,D,E sql;
    class F,G analysis;
    class I,J,K,L forecast;
    class H,M output;
```

### 4. 伪代码 → Python 映射表

| 伪代码步骤                            | Python 结构（list /dict/ Pandas）                             |
| --------------------------------------- | --------------------------------------------------------------- |
| 读取 products、sales、stores 三张 csv | pd.read\_csv () 返回 3 个 pd.DataFrame                        |
| SQL 三表关联、分组 KPI 计算           | sqlite3 内存数据库 + pd.read\_sql\_query () 得到 pd.DataFrame |
| BUILD 产品→销量字典                  | `product_quantity: dict[str, int] = {}`                   |
| BUILD 门店 KPI 字典列表               | `store_kpi_list: list[dict] = []`                         |
| BUILD 潜在滞销产品字典列表            | `slow_movers: list[dict] = []`                            |
| 生成门店、产品统计聚合结果            | `product_summary = pd.DataFrame(groupby聚合)`             |
| 生成 7 天销售预测数据集               | `forecast: pd.DataFrame`                                  |
| 绘制业务图表                          | PIL Image/ImageDraw 绘制 PNG 图片                             |

## 5. 预期产出

| 产出                                    | 格式                  | 受众         |
| ----------------------------------------- | ----------------------- | -------------- |
| 门店业绩汇总表                          | 控制台打印 / CSV 文件 | 运营经理     |
| 产品销量 & 滞销风险清单                 | 字典列表导出 CSV      | 库存管理团队 |
| 图表 1：各门店销售额柱状图              | PNG 图片              | 业务汇报     |
| 图表 2：各产品销售数量柱状图            | PNG 图片              | 业务汇报     |
| 图表 3：低需求产品库存积压预警图        | PNG 图片              | 业务汇报     |
| 可选图表 4：未来 7 天销售预测备货预警图 | PNG 图片              | 业务汇报     |
| 7 天销售预测数据集                      | CSV 文件              | 库存管理团队 |
| 业务优化建议文档                        | Markdown 报告         | 零售商管理层 |

---
