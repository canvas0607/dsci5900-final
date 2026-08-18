"""End-to-end retail sales and potential overstock analysis pipeline."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SQL_FILE = ROOT / "sql" / "retail_analysis.sql"
DB_FILE = ROOT / "retail.db"
OUTPUT_DIR = ROOT / "deliverables"
CHART_DIR = OUTPUT_DIR / "charts"
EXPORT_DIR = OUTPUT_DIR / "exports"

PRODUCT_NAME_ZH = {
    "Wireless Headphones": "无线耳机",
    "Bluetooth Speaker": "蓝牙音箱",
    "Office Chair": "办公椅",
    "Laptop Charger": "笔记本电脑充电器",
    "Desk Lamp": "台灯",
}
STORE_NAME_ZH = {"Chicago": "芝加哥", "New York": "纽约", "Los Angeles": "洛杉矶"}


def ensure_output_directories() -> None:
    """Create all generated-output directories."""
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)


def load_and_validate_source_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load source CSVs and fail early when relational or amount checks fail."""
    products = pd.read_csv(DATA_DIR / "products.csv")
    sales = pd.read_csv(DATA_DIR / "sales.csv", parse_dates=["sale_date"])
    stores = pd.read_csv(DATA_DIR / "stores.csv")

    required = {
        "products": (products, {"product_id", "product_name", "category", "cost_price", "retail_price"}),
        "sales": (sales, {"sale_id", "product_id", "store_id", "sale_date", "quantity", "total_amount"}),
        "stores": (stores, {"store_id", "store_location", "monthly_rent"}),
    }
    for table_name, (frame, columns) in required.items():
        missing = columns.difference(frame.columns)
        if missing:
            raise ValueError(f"{table_name} is missing columns: {sorted(missing)}")
        if frame.empty:
            raise ValueError(f"{table_name} contains no rows")

    if not products["product_id"].is_unique:
        raise ValueError("products.product_id must be unique")
    if not stores["store_id"].is_unique:
        raise ValueError("stores.store_id must be unique")
    if not sales["sale_id"].is_unique:
        raise ValueError("sales.sale_id must be unique")
    if sales[list(required["sales"][1])].isna().any().any():
        raise ValueError("sales contains missing required values")
    if not set(sales["product_id"]).issubset(set(products["product_id"])):
        raise ValueError("sales contains an unknown product_id")
    if not set(sales["store_id"]).issubset(set(stores["store_id"])):
        raise ValueError("sales contains an unknown store_id")
    if (sales["quantity"] <= 0).any():
        raise ValueError("sales.quantity must be positive")

    amount_check = sales.merge(products[["product_id", "retail_price"]], on="product_id")
    expected_amount = amount_check["quantity"] * amount_check["retail_price"]
    if not (expected_amount.sub(amount_check["total_amount"]).abs() < 0.01).all():
        raise ValueError("A total_amount does not equal quantity × retail_price")

    sales["sale_date"] = sales["sale_date"].dt.strftime("%Y-%m-%d")
    return products, sales, stores


def create_database(
    products: pd.DataFrame, sales: pd.DataFrame, stores: pd.DataFrame
) -> sqlite3.Connection:
    """Create a reproducible SQLite database from the validated CSV tables."""
    connection = sqlite3.connect(DB_FILE)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        DROP TABLE IF EXISTS sales;
        DROP TABLE IF EXISTS products;
        DROP TABLE IF EXISTS stores;

        CREATE TABLE products (
            product_id INTEGER PRIMARY KEY,
            product_name TEXT NOT NULL,
            category TEXT NOT NULL,
            cost_price REAL NOT NULL CHECK (cost_price >= 0),
            retail_price REAL NOT NULL CHECK (retail_price >= 0)
        );

        CREATE TABLE stores (
            store_id INTEGER PRIMARY KEY,
            store_location TEXT NOT NULL,
            monthly_rent REAL NOT NULL CHECK (monthly_rent >= 0)
        );

        CREATE TABLE sales (
            sale_id INTEGER PRIMARY KEY,
            product_id INTEGER NOT NULL REFERENCES products(product_id),
            store_id INTEGER NOT NULL REFERENCES stores(store_id),
            sale_date TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            total_amount REAL NOT NULL CHECK (total_amount >= 0)
        );
        """
    )
    products.to_sql("products", connection, if_exists="append", index=False)
    stores.to_sql("stores", connection, if_exists="append", index=False)
    sales.to_sql("sales", connection, if_exists="append", index=False)
    connection.commit()
    return connection


def parse_named_queries(sql_text: str) -> dict[str, str]:
    """Convert '-- name: query_name' SQL sections into an auditable dictionary."""
    pattern = re.compile(
        r"-- name:\s*([a-zA-Z0-9_]+)\s*(.*?;)(?=\s*-- name:|\s*\Z)",
        flags=re.DOTALL,
    )
    queries = {name: statement.strip() for name, statement in pattern.findall(sql_text)}
    if not queries:
        raise ValueError("No named SQL queries were found")
    return queries


def execute_sql_queries(connection: sqlite3.Connection) -> dict[str, pd.DataFrame]:
    """Execute each named query and export its clean result as CSV."""
    queries = parse_named_queries(SQL_FILE.read_text(encoding="utf-8"))
    results: dict[str, pd.DataFrame] = {}
    for name, query in queries.items():
        frame = pd.read_sql_query(query, connection)
        results[name] = frame
        frame.to_csv(EXPORT_DIR / f"{name}.csv", index=False)
    return results


def build_product_quantity_dict(detail: pd.DataFrame) -> dict[str, int]:
    """Core skill: organize total product quantities in a dictionary."""
    totals = (
        detail.groupby("product_name", as_index=False)["quantity"]
        .sum()
        .sort_values("quantity", ascending=False)
    )
    return {
        PRODUCT_NAME_ZH.get(row.product_name, row.product_name): int(row.quantity)
        for row in totals.itertuples(index=False)
    }


def build_store_kpi_list(store_frame: pd.DataFrame) -> list[dict]:
    """Core skill: organize store-level metrics as a sorted list of dictionaries."""
    store_kpis: list[dict] = []
    for row in store_frame.itertuples(index=False):
        store_kpis.append(
            {
                "store_location": STORE_NAME_ZH.get(row.store_location, row.store_location),
                "total_revenue": float(row.total_revenue),
                "total_units": int(row.total_units),
                "transaction_count": int(row.transaction_count),
                "average_sale_value": float(row.average_sale_value),
                "estimated_profit": float(row.estimated_profit),
            }
        )
    return sorted(store_kpis, key=lambda item: item["total_revenue"], reverse=True)


def build_slow_mover_list(
    product_quantity: dict[str, int], threshold: int = 3
) -> list[dict]:
    """Core skill: flag low-volume products without claiming measured inventory."""
    return [
        {
            "product_name": product_name,
            "total_units": units,
            "flag": "潜在库存积压风险",
        }
        for product_name, units in product_quantity.items()
        if units < threshold
    ]


FONT_REGULAR = Path("/System/Library/Fonts/STHeiti Light.ttc")
FONT_BOLD = Path("/System/Library/Fonts/STHeiti Light.ttc")


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Load a consistent font for portable, headless PNG generation."""
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size)


def centered_text(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, text_font: ImageFont.FreeTypeFont, fill: str = "#172033") -> None:
    box = draw.multiline_textbbox((0, 0), text, font=text_font, align="center", spacing=8)
    draw.multiline_text((xy[0] - (box[2] - box[0]) / 2, xy[1] - (box[3] - box[1]) / 2), text, font=text_font, fill=fill, align="center", spacing=8)


def chart_revenue_by_store(store_kpis: pd.DataFrame) -> Path:
    frame = store_kpis.sort_values("total_revenue", ascending=False).reset_index(drop=True)
    image = Image.new("RGB", (1600, 900), "white")
    draw = ImageDraw.Draw(image)
    centered_text(draw, (800, 70), "各门店销售额", font(42, True))
    left, top, right, bottom = 180, 170, 1500, 730
    draw.line((left, top, left, bottom), fill="#546170", width=3)
    draw.line((left, bottom, right, bottom), fill="#546170", width=3)
    maximum = float(frame["total_revenue"].max()) * 1.2
    for tick in range(0, 601, 100):
        y = bottom - (tick / maximum) * (bottom - top)
        draw.line((left - 10, y, right, y), fill="#E2E8F0", width=2)
        draw.text((left - 120, y - 14), f"${tick}", font=font(24), fill="#546170")
    bar_width, gap = 260, 120
    colors = ["#1565C0", "#42A5F5", "#90CAF9"]
    for index, row in frame.iterrows():
        x0 = left + 130 + index * (bar_width + gap)
        height = float(row.total_revenue) / maximum * (bottom - top)
        y0 = bottom - height
        draw.rounded_rectangle((x0, y0, x0 + bar_width, bottom), radius=14, fill=colors[index])
        centered_text(draw, (x0 + bar_width // 2, int(y0 - 35)), f"${row.total_revenue:,.2f}", font(25, True))
        store_names = {"Chicago": "芝加哥", "New York": "纽约", "Los Angeles": "洛杉矶"}
        centered_text(draw, (x0 + bar_width // 2, bottom + 45), store_names.get(row.store_location, row.store_location), font(26))
    centered_text(draw, (800, 850), "数据来源：产品表、销售表与门店表的关联结果", font(20), "#596579")
    path = CHART_DIR / "revenue_by_store.png"
    image.save(path)
    return path


def chart_units_by_product(detail: pd.DataFrame) -> Path:
    frame = detail.groupby("product_name", as_index=False)["quantity"].sum().rename(columns={"quantity": "total_units"}).sort_values("total_units").reset_index(drop=True)
    image = Image.new("RGB", (1600, 950), "white")
    draw = ImageDraw.Draw(image)
    centered_text(draw, (800, 65), "各产品销售数量", font(42, True))
    left, top, right = 430, 160, 1480
    row_height, maximum = 125, int(frame["total_units"].max()) + 1
    threshold_x = left + 3 / maximum * (right - left)
    draw.line((threshold_x, top - 20, threshold_x, top + row_height * len(frame) - 20), fill="#C62828", width=4)
    draw.text((threshold_x + 10, top - 55), "复核阈值：3 件", font=font(22), fill="#C62828")
    product_names = {
        "Wireless Headphones": "无线耳机",
        "Bluetooth Speaker": "蓝牙音箱",
        "Office Chair": "办公椅",
        "Laptop Charger": "笔记本电脑充电器",
        "Desk Lamp": "台灯",
    }
    for index, row in frame.iterrows():
        y = top + index * row_height
        draw.text((30, y + 23), product_names.get(row.product_name, row.product_name), font=font(27), fill="#172033")
        width = int(row.total_units / maximum * (right - left))
        color = "#EF9A9A" if row.total_units < 3 else "#26A69A"
        draw.rounded_rectangle((left, y + 15, left + width, y + 75), radius=12, fill=color)
        draw.text((left + width + 14, y + 27), f"{row.total_units} 件", font=font(24, True), fill="#172033")
    centered_text(draw, (800, 905), "低销量仅表示潜在风险，不代表已经确认库存积压", font(20), "#596579")
    path = CHART_DIR / "units_by_product.png"
    image.save(path)
    return path


def chart_category_revenue_profit(category_kpis: pd.DataFrame) -> Path:
    frame = category_kpis.sort_values("total_revenue", ascending=False).reset_index(drop=True)
    image = Image.new("RGB", (1500, 900), "white")
    draw = ImageDraw.Draw(image)
    centered_text(draw, (750, 65), "各产品类别销售额与估算毛利润", font(40, True))
    left, top, right, bottom = 180, 175, 1400, 725
    draw.line((left, top, left, bottom), fill="#546170", width=3)
    draw.line((left, bottom, right, bottom), fill="#546170", width=3)
    maximum = float(frame["total_revenue"].max()) * 1.2
    group_centers = [500, 1080]
    for tick in range(0, 1001, 200):
        y = bottom - tick / maximum * (bottom - top)
        draw.line((left - 10, y, right, y), fill="#E2E8F0", width=2)
        draw.text((left - 120, y - 14), f"${tick}", font=font(22), fill="#546170")
    for index, row in frame.iterrows():
        center = group_centers[index]
        for offset, value, color in [(-100, row.total_revenue, "#3949AB"), (100, row.estimated_profit, "#66BB6A")]:
            height = float(value) / maximum * (bottom - top)
            x0, y0 = center + offset - 75, bottom - height
            draw.rounded_rectangle((x0, y0, x0 + 150, bottom), radius=10, fill=color)
            centered_text(draw, (x0 + 75, int(y0 - 30)), f"${value:,.0f}", font(23, True))
        category_names = {"Electronics": "电子产品", "Furniture": "家具"}
        centered_text(draw, (center, bottom + 45), category_names.get(row.category, row.category), font(28))
    draw.rectangle((930, 125, 960, 155), fill="#3949AB")
    draw.text((975, 123), "销售额", font=font(23), fill="#172033")
    draw.rectangle((1130, 125, 1160, 155), fill="#66BB6A")
    draw.text((1175, 123), "估算毛利润", font=font(23), fill="#172033")
    path = CHART_DIR / "category_revenue_profit.png"
    image.save(path)
    return path


def draw_pipeline_flowchart() -> Path:
    labels = [
        "原始 CSV 数据表\n产品 • 销售 • 门店",
        "数据验证\n类型 • 编号 • 金额",
        "SQLite 数据提取\n连接 • 分组 • 条件筛选",
        "Python / Pandas\n筛选 • 排序 • 聚合",
        "列表与字典\n产品 • 门店指标\n潜在风险标记",
        "最终输出\n图表 • CSV\n业务建议",
    ]
    colors = ["#E3F2FD", "#E8F5E9", "#FFF3E0", "#F3E5F5", "#E0F2F1", "#FFFDE7"]
    image = Image.new("RGB", (2400, 720), "white")
    draw = ImageDraw.Draw(image)
    centered_text(draw, (1200, 85), "零售数据处理流水线", font(48, True))
    box_width, box_height, gap, start_x, y = 330, 190, 60, 60, 225
    for index, (label, color) in enumerate(zip(labels, colors)):
        x = start_x + index * (box_width + gap)
        draw.rounded_rectangle((x, y, x + box_width, y + box_height), radius=20, fill=color, outline="#455A64", width=4)
        centered_text(draw, (x + box_width // 2, y + box_height // 2), label, font(21, True))
        if index < len(labels) - 1:
            arrow_start, arrow_end = x + box_width + 8, x + box_width + gap - 8
            draw.line((arrow_start, y + box_height // 2, arrow_end, y + box_height // 2), fill="#455A64", width=6)
            draw.polygon([(arrow_end, y + box_height // 2), (arrow_end - 18, y + box_height // 2 - 13), (arrow_end - 18, y + box_height // 2 + 13)], fill="#455A64")
    centered_text(draw, (1200, 610), "经过验证的关系数据由 SQL 提取进入可复现的 Python 分析，并最终支持业务决策。", font(26), "#455A64")
    path = OUTPUT_DIR / "pipeline_flowchart.png"
    image.save(path)
    return path


def save_structured_results(
    product_quantity: dict[str, int],
    store_kpis: list[dict],
    slow_movers: list[dict],
) -> Path:
    result = {
        "product_quantity_dictionary": product_quantity,
        "store_kpi_list": store_kpis,
        "slow_mover_list": slow_movers,
    }
    path = OUTPUT_DIR / "structured_results.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return path


def write_analysis_report(
    detail: pd.DataFrame,
    store_kpis: list[dict],
    slow_movers: list[dict],
) -> Path:
    total_revenue = detail["total_amount"].sum()
    total_units = int(detail["quantity"].sum())
    total_profit = detail["estimated_profit"].sum()
    top_store = store_kpis[0]
    slow_names = "、".join(item["product_name"] for item in slow_movers)
    top_store_name = top_store["store_location"]
    report = f"""# 零售库存与销售分析

## 执行摘要

该样本包含 {len(detail)} 笔交易，共销售 {total_units} 件商品。总销售额为 ${total_revenue:,.2f}，未扣除租金及其他运营成本前的估算毛利润为 ${total_profit:,.2f}。

## 关键发现

- {top_store_name}的观察期销售额最高，为 ${top_store['total_revenue']:,.2f}。
- 按“销量低于 3 件”的规则识别出的潜在滞销产品：{slow_names}。
- 滞销标记仅表示需求信号。由于未提供当前库存数量，无法确认是否实际库存积压。
- 月租金仅作为背景信息，不从这四天的销售样本中扣除。

## 业务建议

1. 优先监控高销量产品的补货需求。
2. 复核潜在滞销产品的采购量，并考虑有针对性的促销活动。
3. 在门店之间调拨库存前，先研究销售表现最佳门店的成功做法。
4. 在做出重大采购决策前，补充当前库存量、再订货点及更长周期的销售历史。

## 分析方法

数据流水线首先验证三个 CSV 文件并导入 SQLite，然后连接关系表、计算关键绩效指标、导出清理后的查询结果，使用 Python 列表和字典组织数据，最后生成专业图表。
"""
    path = OUTPUT_DIR / "analysis_report.md"
    path.write_text(report, encoding="utf-8")
    return path


def main() -> None:
    ensure_output_directories()
    products, sales, stores = load_and_validate_source_data()
    connection = create_database(products, sales, stores)
    try:
        query_results = execute_sql_queries(connection)
    finally:
        connection.close()

    detail = query_results["sales_detail"]
    product_quantity = build_product_quantity_dict(detail)
    store_kpis = build_store_kpi_list(query_results["store_kpis"])
    slow_movers = build_slow_mover_list(product_quantity, threshold=3)

    generated = [
        chart_revenue_by_store(query_results["store_kpis"]),
        chart_units_by_product(detail),
        chart_category_revenue_profit(query_results["category_kpis"]),
        draw_pipeline_flowchart(),
        save_structured_results(product_quantity, store_kpis, slow_movers),
        write_analysis_report(detail, store_kpis, slow_movers),
    ]

    print("数据流水线运行成功。")
    print(f"数据库：{DB_FILE}")
    print(f"SQL 导出文件数量：{len(query_results)}")
    print("产品销量字典：", product_quantity)
    print("门店指标列表：", store_kpis)
    print("潜在滞销产品：", slow_movers)
    for path in generated:
        print(f"已生成：{path}")


if __name__ == "__main__":
    main()
