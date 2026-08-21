# 零售数据处理流水线

```mermaid
flowchart LR
    A["原始 CSV 数据表<br/>产品表 · 销售表 · 门店表"]
    B["数据验证<br/>字段类型 · 主键 · 外键 · 销售金额"]
    C["SQLite 数据库<br/>建立关系表并导入数据"]
    D["SQL 数据提取<br/>JOIN · GROUP BY · HAVING"]
    E["Python / Pandas 分析<br/>筛选 · 排序 · 分组 · 聚合"]
    F["列表与字典<br/>产品销量 · 门店构成 · 成交稀疏"]
    G["最终输出<br/>图表 · 分析报告 · 有限度观察建议"]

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

## 流程说明

1. 从产品表、销售表和门店表读取原始 CSV 数据。
2. 验证字段、主键、外键、缺失值和销售金额。
3. 将验证后的数据写入 SQLite 关系数据库。
4. 使用 SQL 连接数据表，并通过 `GROUP BY` 和 `HAVING` 提取关键绩效指标。
5. 将 SQL 查询结果导入 Pandas，完成筛选、排序、分组和聚合。
6. 使用字典保存产品销量，使用字典列表保存门店构成（含最大一笔占比）和成交稀疏产品。
7. 输出图表、分析报告和有限度的观察建议；不把小样本结论写成补货或复制门店经验。
