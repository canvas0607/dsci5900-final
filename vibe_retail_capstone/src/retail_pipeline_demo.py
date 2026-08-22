"""
零售数据分析与销售预测 - 单文件课堂演示版

运行方式：
    python src/retail_pipeline_demo.py

本文件从上到下演示：
CSV → 数据验证 → SQLite/SQL → Pandas → 列表/字典
→ 描述性分析 → PNG 图表 → 未来 7 天基线预测
"""

from __future__ import annotations

import sqlite3
import math
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFont


# =============================================================================
# 0. 路径与中文名称
# =============================================================================

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "deliverables"
CHART_DIR = OUTPUT_DIR / "charts"
FORECAST_DIR = OUTPUT_DIR / "forecast"
FONT_PATH = Path("/System/Library/Fonts/STHeiti Light.ttc")

PRODUCT_NAME_ZH = {
    "Wireless Headphones": "无线耳机",
    "Bluetooth Speaker": "蓝牙音箱",
    "Office Chair": "办公椅",
    "Laptop Charger": "笔记本电脑充电器",
    "Desk Lamp": "台灯",
}
STORE_NAME_ZH = {
    "Chicago": "芝加哥",
    "New York": "纽约",
    "Los Angeles": "洛杉矶",
}


def show_step(number: int, title: str) -> None:
    """在控制台中清楚显示演示步骤。"""
    print(f"\n{'=' * 70}\n步骤 {number}：{title}\n{'=' * 70}")


def font(size: int) -> ImageFont.FreeTypeFont:
    """加载支持中文的字体。"""
    return ImageFont.truetype(str(FONT_PATH), size)


# =============================================================================
# 1. 读取并验证原始 CSV
# =============================================================================

def load_and_validate() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """读取关系表并检查字段、主键、外键、库存和销售金额。"""
    products = pd.read_csv(DATA_DIR / "products.csv")
    sales = pd.read_csv(DATA_DIR / "sales.csv", parse_dates=["sale_date"])
    stores = pd.read_csv(DATA_DIR / "stores.csv")
    inventory = pd.read_csv(DATA_DIR / "inventory.csv", parse_dates=["snapshot_date"])

    assert products["product_id"].is_unique, "产品编号存在重复"
    assert stores["store_id"].is_unique, "门店编号存在重复"
    assert sales["sale_id"].is_unique, "销售编号存在重复"
    assert set(sales["product_id"]).issubset(set(products["product_id"])), "存在未知产品"
    assert set(sales["store_id"]).issubset(set(stores["store_id"])), "存在未知门店"
    assert (sales["quantity"] > 0).all(), "销售数量必须为正数"
    assert not inventory.duplicated(["product_id", "store_id"]).any(), "库存记录存在重复"
    assert set(inventory["product_id"]).issubset(set(products["product_id"])), "库存表存在未知产品"
    assert set(inventory["store_id"]).issubset(set(stores["store_id"])), "库存表存在未知门店"
    assert (inventory["current_stock"] >= 0).all(), "库存数量不能为负数"
    assert inventory["snapshot_date"].nunique() == 1, "库存快照日期必须一致"

    # 核对销售金额：数量 × 零售价应等于总金额。
    amount_check = sales.merge(
        products[["product_id", "retail_price"]], on="product_id"
    )
    expected = amount_check["quantity"] * amount_check["retail_price"]
    assert (expected.sub(amount_check["total_amount"]).abs() < 0.01).all(), "销售金额错误"

    print(
        f"产品：{len(products)} 种；门店：{len(stores)} 家；"
        f"销售记录：{len(sales)} 笔；库存记录：{len(inventory)} 条"
    )
    print("数据质量检查：通过")
    return products, sales, stores, inventory


# =============================================================================
# 2. SQLite 建库与 SQL 提取
# =============================================================================

def run_sql_pipeline(
    products: pd.DataFrame,
    sales: pd.DataFrame,
    stores: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """建立内存数据库，执行三表连接和门店 KPI 查询。"""
    connection = sqlite3.connect(":memory:")
    products.to_sql("products", connection, index=False)
    stores.to_sql("stores", connection, index=False)
    sales.assign(sale_date=sales["sale_date"].dt.strftime("%Y-%m-%d")).to_sql(
        "sales", connection, index=False
    )

    # SQL 查询 1：连接三张表，并计算每一行的估算毛利润。
    detail_sql = """
    SELECT
        s.sale_id,
        s.sale_date,
        p.product_id,
        p.product_name,
        p.category,
        st.store_id,
        st.store_location,
        s.quantity,
        p.retail_price,
        s.total_amount,
        ROUND(s.total_amount - p.cost_price * s.quantity, 2) AS estimated_profit
    FROM sales AS s
    JOIN products AS p ON s.product_id = p.product_id
    JOIN stores AS st ON s.store_id = st.store_id
    ORDER BY s.sale_date, s.sale_id;
    """

    # SQL 查询 2：使用 GROUP BY 计算门店 KPI。
    store_sql = """
    SELECT
        st.store_location,
        COUNT(s.sale_id) AS transaction_count,
        SUM(s.quantity) AS total_units,
        ROUND(SUM(s.total_amount), 2) AS total_revenue,
        ROUND(AVG(s.total_amount), 2) AS average_sale_value,
        ROUND(SUM(s.total_amount - p.cost_price * s.quantity), 2) AS estimated_profit
    FROM sales AS s
    JOIN products AS p ON s.product_id = p.product_id
    JOIN stores AS st ON s.store_id = st.store_id
    GROUP BY st.store_id, st.store_location
    HAVING COUNT(s.sale_id) >= 2
    ORDER BY total_revenue DESC;
    """

    detail = pd.read_sql_query(detail_sql, connection, parse_dates=["sale_date"])
    store_kpis = pd.read_sql_query(store_sql, connection)
    connection.close()

    print("SQL 三表连接结果（前 5 行）：")
    print(detail.head().to_string(index=False))
    print("\n门店 KPI：")
    print(store_kpis.to_string(index=False))
    return detail, store_kpis


# =============================================================================
# 3. Pandas 分析 + 列表和字典
# =============================================================================

def analyze_with_pandas(
    detail: pd.DataFrame,
    store_frame: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, int], list[dict], list[dict]]:
    """使用 Pandas 聚合，再显式建立字典和字典列表。"""
    product_summary = (
        detail.groupby(["product_name", "category"], as_index=False)
        .agg(total_units=("quantity", "sum"), total_revenue=("total_amount", "sum"))
        .sort_values("total_units", ascending=False)
    )

    # 核心技能 1：产品名称为键、销量为值的字典。
    product_quantity: dict[str, int] = {
        PRODUCT_NAME_ZH.get(row.product_name, row.product_name): int(row.total_units)
        for row in product_summary.itertuples(index=False)
    }

    # 核心技能 2：每家门店使用一个字典，所有门店组成列表。
    store_kpi_list: list[dict] = []
    for row in store_frame.itertuples(index=False):
        store_kpi_list.append(
            {
                "门店": STORE_NAME_ZH.get(row.store_location, row.store_location),
                "销售额": float(row.total_revenue),
                "销量": int(row.total_units),
                "交易数": int(row.transaction_count),
                "平均单笔销售额": float(row.average_sale_value),
                "估算毛利润": float(row.estimated_profit),
            }
        )
    store_kpi_list = sorted(
        store_kpi_list, key=lambda item: item["销售额"], reverse=True
    )

    # 核心技能 3：使用列表推导式标记潜在滞销产品。
    slow_movers: list[dict] = [
        {"产品": name, "销量": units, "标记": "潜在库存积压风险"}
        for name, units in product_quantity.items()
        if units < 3
    ]

    print("产品销量字典：", product_quantity)
    print("门店指标字典列表：", store_kpi_list)
    print("潜在滞销产品列表：", slow_movers)
    return product_summary, product_quantity, store_kpi_list, slow_movers


# =============================================================================
# 4. 描述性分析图表
# =============================================================================

def draw_horizontal_bar_chart(
    labels: list[str],
    values: list[float],
    title: str,
    value_format: str,
    output_name: str,
    note: str,
) -> Path:
    """生成适合报告展示的中文横向柱状图。"""
    image = Image.new("RGB", (1600, 900), "white")
    draw = ImageDraw.Draw(image)
    title_box = draw.textbbox((0, 0), title, font=font(42))
    draw.text(((1600 - title_box[2]) / 2, 45), title, font=font(42), fill="#172033")

    left, top, right = 410, 160, 1450
    row_height = min(150, 600 // len(labels))
    maximum = max(values) * 1.18 if values else 1
    for index, (label, value) in enumerate(zip(labels, values)):
        y = top + index * row_height
        draw.text((35, y + 20), label, font=font(27), fill="#172033")
        width = int(value / maximum * (right - left))
        draw.rounded_rectangle(
            (left, y + 12, left + width, y + 76), radius=12, fill="#1E88E5"
        )
        draw.text(
            (left + width + 14, y + 25),
            value_format.format(value),
            font=font(24),
            fill="#172033",
        )
    note_box = draw.textbbox((0, 0), note, font=font(20))
    draw.text(((1600 - note_box[2]) / 2, 845), note, font=font(20), fill="#596579")
    path = OUTPUT_DIR / output_name
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def create_analysis_charts(
    product_summary: pd.DataFrame,
    store_kpis: list[dict],
) -> list[Path]:
    """根据 Pandas 汇总结果生成两张描述性分析 PNG。"""
    store_chart = draw_horizontal_bar_chart(
        labels=[item["门店"] for item in reversed(store_kpis)],
        values=[item["销售额"] for item in reversed(store_kpis)],
        title="各门店销售额",
        value_format="${:,.2f}",
        output_name="charts/revenue_by_store.png",
        note="数据来源：三张关系表的 SQL 连接与 Pandas 汇总结果",
    )
    product_order = product_summary.sort_values("total_units")
    product_chart = draw_horizontal_bar_chart(
        labels=[PRODUCT_NAME_ZH.get(name, name) for name in product_order["product_name"]],
        values=[float(value) for value in product_order["total_units"]],
        title="各产品销售数量",
        value_format="{:.0f} 件",
        output_name="charts/units_by_product.png",
        note="低销量表示潜在风险，不代表已经确认库存积压",
    )
    return [store_chart, product_chart]


def create_inventory_warning_chart(
    products: pd.DataFrame,
    sales: pd.DataFrame,
    inventory: pd.DataFrame,
) -> tuple[Path, pd.DataFrame]:
    """用同期库存/销量计算库销比，并生成库存积压预警图。"""
    units = sales.groupby("product_id", as_index=False).agg(
        period_units_sold=("quantity", "sum")
    )
    stock = inventory.groupby("product_id", as_index=False).agg(
        current_stock=("current_stock", "sum")
    )
    risk = products[["product_id", "product_name"]].merge(stock, on="product_id")
    risk = risk.merge(units, on="product_id", how="left")
    risk["period_units_sold"] = risk["period_units_sold"].fillna(0)
    risk["inventory_sales_ratio"] = risk.apply(
        lambda row: (
            row["current_stock"] / row["period_units_sold"]
            if row["period_units_sold"] > 0
            else float("inf")
        ),
        axis=1,
    )
    risk["warning"] = risk.apply(
        lambda row: (
            "高风险：有库存但零销量"
            if row["period_units_sold"] == 0 and row["current_stock"] > 0
            else "积压警告"
            if row["inventory_sales_ratio"] > 3
            else "库存偏高"
            if row["inventory_sales_ratio"] > 2
            else "暂未预警"
        ),
        axis=1,
    )
    risk = risk.sort_values("inventory_sales_ratio", ascending=False)

    image = Image.new("RGB", (1600, 930), "white")
    draw = ImageDraw.Draw(image)
    title = "低需求产品库存积压预警（同期库销比）"
    title_box = draw.textbbox((0, 0), title, font=font(40))
    draw.text(((1600 - title_box[2]) / 2, 40), title, font=font(40), fill="#172033")
    draw.text((95, 112), "库销比 = 当前库存 ÷ 同期销量；超过 3 触发积压警告", font=font(23), fill="#596579")

    left, top, right, row_height = 460, 180, 1400, 125
    finite_values = risk["inventory_sales_ratio"].replace(float("inf"), pd.NA).dropna()
    maximum = max(float(finite_values.max()) if not finite_values.empty else 1, 3.5) * 1.12
    threshold_x = left + int(3 / maximum * (right - left))
    draw.line((threshold_x, top - 15, threshold_x, top + row_height * len(risk) - 25), fill="#D32F2F", width=4)
    draw.text((threshold_x + 8, top - 48), "警戒线 3", font=font(20), fill="#D32F2F")

    for index, row in enumerate(risk.itertuples(index=False)):
        y = top + index * row_height
        ratio = float(row.inventory_sales_ratio)
        display_ratio = maximum if ratio == float("inf") else ratio
        color = "#D32F2F" if ratio > 3 else "#F9A825" if ratio > 2 else "#2E7D32"
        label = PRODUCT_NAME_ZH.get(row.product_name, row.product_name)
        draw.text((35, y + 12), label, font=font(26), fill="#172033")
        draw.text(
            (35, y + 52),
            f"库存 {int(row.current_stock)}｜销量 {int(row.period_units_sold)}",
            font=font(19),
            fill="#596579",
        )
        width = int(display_ratio / maximum * (right - left))
        draw.rounded_rectangle((left, y + 8, left + width, y + 65), radius=10, fill=color)
        ratio_text = "∞" if ratio == float("inf") else f"{ratio:.2f}"
        draw.text((left + width + 12, y + 11), f"{ratio_text}  {row.warning}", font=font(21), fill=color)

    draw.text(
        (155, 865),
        "项目假设：库存快照与销量属于同一统计期；阈值仅用于教学型风险筛查",
        font=font(21),
        fill="#596579",
    )
    path = CHART_DIR / "inventory_overstock_warning.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path, risk


# =============================================================================
# 5. 未来 7 天销售基线预测
# =============================================================================

def build_sales_forecast(
    products: pd.DataFrame,
    sales: pd.DataFrame,
) -> tuple[pd.DataFrame, float]:
    """补齐零销量日期，执行一次回测并生成未来 7 天预测。"""
    dates = pd.date_range(sales["sale_date"].min(), sales["sale_date"].max(), freq="D")
    grid = pd.MultiIndex.from_product(
        [dates, products["product_id"]], names=["sale_date", "product_id"]
    ).to_frame(index=False)
    daily_sales = sales.groupby(["sale_date", "product_id"], as_index=False).agg(
        quantity=("quantity", "sum")
    )
    daily = grid.merge(daily_sales, on=["sale_date", "product_id"], how="left")
    daily["quantity"] = daily["quantity"].fillna(0)
    daily = daily.merge(
        products[["product_id", "product_name", "retail_price"]], on="product_id"
    )

    # 简单回测：前三天的产品日均销量预测第四天。
    validation_date = daily["sale_date"].max()
    training = daily[daily["sale_date"] < validation_date]
    actual = daily[daily["sale_date"] == validation_date][["product_id", "quantity"]]
    prediction = training.groupby("product_id", as_index=False).agg(
        predicted=("quantity", "mean")
    )
    backtest = actual.merge(prediction, on="product_id")
    mae = float((backtest["quantity"] - backtest["predicted"]).abs().mean())

    # 最终基线 = 全期日均销量与最近 3 日均值的等权平均。
    all_mean = daily.groupby(
        ["product_id", "product_name", "retail_price"], as_index=False
    ).agg(all_mean=("quantity", "mean"))
    recent_mean = (
        daily[daily["sale_date"] >= validation_date - pd.Timedelta(days=2)]
        .groupby("product_id", as_index=False)
        .agg(recent_3_day_mean=("quantity", "mean"))
    )
    baseline = all_mean.merge(recent_mean, on="product_id")
    baseline["forecast_daily_units"] = (
        baseline["all_mean"] + baseline["recent_3_day_mean"]
    ) / 2

    future_dates = pd.date_range(validation_date + pd.Timedelta(days=1), periods=7)
    future = pd.MultiIndex.from_product(
        [future_dates, baseline["product_id"]],
        names=["forecast_date", "product_id"],
    ).to_frame(index=False)
    forecast = future.merge(baseline, on="product_id")
    forecast["forecast_revenue"] = (
        forecast["forecast_daily_units"] * forecast["retail_price"]
    )
    forecast["product_name_zh"] = forecast["product_name"].map(PRODUCT_NAME_ZH)
    forecast[["forecast_daily_units", "forecast_revenue"]] = forecast[
        ["forecast_daily_units", "forecast_revenue"]
    ].round(2)
    return forecast, mae


def summarize_and_chart_forecast(forecast: pd.DataFrame, mae: float) -> Path:
    """汇总预测、保存 CSV，并生成未来 7 天销售额图表。"""
    summary = forecast.groupby(
        ["product_id", "product_name_zh"], as_index=False
    ).agg(
        forecast_7_day_units=("forecast_daily_units", "sum"),
        forecast_7_day_revenue=("forecast_revenue", "sum"),
    )
    summary[["forecast_7_day_units", "forecast_7_day_revenue"]] = summary[
        ["forecast_7_day_units", "forecast_7_day_revenue"]
    ].round(2)
    FORECAST_DIR.mkdir(parents=True, exist_ok=True)
    forecast.to_csv(FORECAST_DIR / "forecast_next_7_days.csv", index=False)
    summary.to_csv(FORECAST_DIR / "forecast_summary_by_product.csv", index=False)

    ordered = summary.sort_values("forecast_7_day_revenue")
    chart = draw_horizontal_bar_chart(
        labels=list(ordered["product_name_zh"]),
        values=[float(value) for value in ordered["forecast_7_day_revenue"]],
        title="未来 7 天各产品销售额基线预测",
        value_format="${:,.2f}",
        output_name="charts/forecast_7_day_revenue_by_product.png",
        note="教学型预测：历史数据仅 4 天，不能直接用于采购决策",
    )

    print("未来 7 天产品预测汇总：")
    print(summary.sort_values("forecast_7_day_revenue", ascending=False).to_string(index=False))
    print(f"\n一步回测平均绝对误差（MAE）：{mae:.2f} 件")
    print(f"未来 7 天预计销量：{summary['forecast_7_day_units'].sum():.2f} 件")
    print(f"未来 7 天预计销售额：${summary['forecast_7_day_revenue'].sum():,.2f}")
    return chart


def create_restock_warning_chart(
    forecast: pd.DataFrame,
    inventory: pd.DataFrame,
) -> tuple[Path, pd.DataFrame]:
    """比较未来 7 天预测销量与当前库存，并给出最低备货预警。"""
    demand = forecast.groupby(
        ["product_id", "product_name_zh"], as_index=False
    ).agg(forecast_7_day_units=("forecast_daily_units", "sum"))
    stock = inventory.groupby("product_id", as_index=False).agg(
        current_stock=("current_stock", "sum")
    )
    warning = demand.merge(stock, on="product_id")
    warning["projected_stock_after_7_days"] = (
        warning["current_stock"] - warning["forecast_7_day_units"]
    )
    warning["minimum_restock_units"] = warning.apply(
        lambda row: max(
            0, math.ceil(row["forecast_7_day_units"] - row["current_stock"])
        ),
        axis=1,
    )
    warning["status"] = warning.apply(
        lambda row: (
            f"库存紧张｜建议至少备货 {int(row.minimum_restock_units)} 件"
            if row.minimum_restock_units > 0
            else "库存可覆盖预测需求"
        ),
        axis=1,
    )
    warning = warning.sort_values("forecast_7_day_units", ascending=False)

    image = Image.new("RGB", (1700, 980), "white")
    draw = ImageDraw.Draw(image)
    title = "未来 7 天销量预测与库存紧张预警"
    title_box = draw.textbbox((0, 0), title, font=font(40))
    draw.text(((1700 - title_box[2]) / 2, 38), title, font=font(40), fill="#172033")
    draw.text(
        (105, 108),
        "蓝色 = 预测销量｜灰色 = 当前库存｜预测销量超过库存时触发备货预警",
        font=font(22),
        fill="#596579",
    )

    left, top, right, row_height = 420, 180, 1370, 135
    maximum = max(
        float(warning["forecast_7_day_units"].max()),
        float(warning["current_stock"].max()),
    ) * 1.12
    for index, row in enumerate(warning.itertuples(index=False)):
        y = top + index * row_height
        name = row.product_name_zh
        forecast_units = float(row.forecast_7_day_units)
        current_stock = float(row.current_stock)
        forecast_width = int(forecast_units / maximum * (right - left))
        stock_width = int(current_stock / maximum * (right - left))
        warning_color = "#D32F2F" if row.minimum_restock_units > 0 else "#2E7D32"

        draw.text((35, y + 18), name, font=font(25), fill="#172033")
        draw.rounded_rectangle(
            (left, y + 5, left + forecast_width, y + 48), radius=9, fill="#1976D2"
        )
        draw.rounded_rectangle(
            (left, y + 58, left + stock_width, y + 101), radius=9, fill="#90A4AE"
        )
        draw.text(
            (left + forecast_width + 12, y + 9),
            f"预测 {forecast_units:.2f} 件",
            font=font(19),
            fill="#1976D2",
        )
        draw.text(
            (left + stock_width + 12, y + 62),
            f"库存 {int(current_stock)} 件",
            font=font(19),
            fill="#596579",
        )
        draw.text((1390, y + 35), row.status, font=font(18), fill=warning_color)

    draw.text(
        (125, 900),
        "最低备货量 = 向上取整（未来 7 天预测销量 − 当前库存）；未包含安全库存和补货提前期",
        font=font(21),
        fill="#596579",
    )
    path = CHART_DIR / "forecast_inventory_restock_warning.png"
    image.save(path)
    return path, warning


def write_results_preview(charts: list[Path], forecast_chart: Path) -> Path:
    """生成一个 Markdown 预览页，方便直接查看运行产生的图片。"""
    preview = """# 零售分析与销售预测图片

## 各门店销售额

![各门店销售额](charts/revenue_by_store.png)

## 各产品销售数量

![各产品销售数量](charts/units_by_product.png)

## 低需求产品库存积压预警

![低需求产品库存积压预警](charts/inventory_overstock_warning.png)

## 未来 7 天销售额预测

![未来 7 天销售额预测](charts/forecast_7_day_revenue_by_product.png)

## 未来 7 天库存紧张与备货预警

![未来 7 天库存紧张与备货预警](charts/forecast_inventory_restock_warning.png)
"""
    path = OUTPUT_DIR / "results_preview.md"
    path.write_text(preview, encoding="utf-8")
    return path


# =============================================================================
# 6. 主程序：课堂演示时从这里开始运行
# =============================================================================

def main() -> None:
    """按照完整业务流水线依次运行所有步骤。"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CHART_DIR.mkdir(parents=True, exist_ok=True)

    show_step(1, "读取并验证 CSV 数据")
    products, sales, stores, inventory = load_and_validate()

    show_step(2, "建立 SQLite 数据库并执行 SQL 查询")
    detail, store_frame = run_sql_pipeline(products, sales, stores)

    show_step(3, "使用 Pandas、列表和字典分析数据")
    product_summary, product_quantity, store_kpis, slow_movers = analyze_with_pandas(
        detail, store_frame
    )

    show_step(4, "生成描述性分析图表")
    charts = create_analysis_charts(product_summary, store_kpis)
    for chart in charts:
        print(f"已生成：{chart}")

    show_step(5, "计算同期库销比并生成库存积压预警")
    inventory_chart, inventory_risk = create_inventory_warning_chart(
        products, sales, inventory
    )
    print(inventory_risk.to_string(index=False))
    print(f"已生成：{inventory_chart}")

    show_step(6, "建立未来 7 天销售基线预测")
    forecast, mae = build_sales_forecast(products, sales)
    forecast_chart = summarize_and_chart_forecast(forecast, mae)
    print(f"已生成：{forecast_chart}")

    restock_chart, restock_warning = create_restock_warning_chart(forecast, inventory)
    print("\n未来 7 天库存覆盖与备货建议：")
    print(restock_warning.to_string(index=False))
    print(f"已生成：{restock_chart}")

    preview = write_results_preview(charts, forecast_chart)
    print(f"图片预览页面：{preview}")

    show_step(7, "演示完成")
    print("本次演示已完成数据验证、SQL、Pandas、列表/字典、图表和预测。")
    print(f"预测图片保存位置：{forecast_chart.resolve()}")
    print(f"请打开图片预览页面：{preview.resolve()}")
    print("重要说明：预测仅用于展示方法，不代表高可信商业预测。")


if __name__ == "__main__":
    main()
