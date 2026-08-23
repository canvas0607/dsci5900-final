"""
零售数据分析与销售预测 - 单文件课堂演示版

运行方式：
    python deliverables/03_analysis.py

本文件从上到下演示：
CSV → 数据验证 → SQLite/SQL → Pandas → 列表/字典
→ 描述性分析 → PNG 图表 → 未来 7 天基线预测
"""

from __future__ import annotations

import sqlite3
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

def load_and_validate() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """读取三张关系表并检查主键、外键和销售金额。"""
    products = pd.read_csv(DATA_DIR / "products.csv")
    sales = pd.read_csv(DATA_DIR / "sales.csv", parse_dates=["sale_date"])
    stores = pd.read_csv(DATA_DIR / "stores.csv")

    assert products["product_id"].is_unique, "产品编号存在重复"
    assert stores["store_id"].is_unique, "门店编号存在重复"
    assert sales["sale_id"].is_unique, "销售编号存在重复"
    assert set(sales["product_id"]).issubset(set(products["product_id"])), "存在未知产品"
    assert set(sales["store_id"]).issubset(set(stores["store_id"])), "存在未知门店"
    assert (sales["quantity"] > 0).all(), "销售数量必须为正数"

    # 核对销售金额：数量 × 零售价应等于总金额。
    amount_check = sales.merge(
        products[["product_id", "retail_price"]], on="product_id"
    )
    expected = amount_check["quantity"] * amount_check["retail_price"]
    assert (expected.sub(amount_check["total_amount"]).abs() < 0.01).all(), "销售金额错误"

    print(f"产品：{len(products)} 种；门店：{len(stores)} 家；销售记录：{len(sales)} 笔")
    print("数据质量检查：通过")
    return products, sales, stores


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
    warning_chart = create_low_demand_warning_chart(product_summary)
    return [store_chart, product_chart, warning_chart]


def create_low_demand_warning_chart(product_summary: pd.DataFrame) -> Path:
    """仅根据真实同期销量标记低需求产品，不推断实际库存数量。"""
    ordered = product_summary.sort_values("total_units")
    image = Image.new("RGB", (1600, 900), "white")
    draw = ImageDraw.Draw(image)
    title = "低需求产品潜在库存积压风险预警"
    title_box = draw.textbbox((0, 0), title, font=font(40))
    draw.text(((1600 - title_box[2]) / 2, 42), title, font=font(40), fill="#172033")
    draw.text(
        (220, 112),
        "判断依据：同期销量低于 3 件标记为潜在风险",
        font=font(23),
        fill="#596579",
    )

    left, top, right, row_height = 430, 175, 1370, 125
    maximum = max(float(ordered["total_units"].max()), 3) * 1.18
    threshold_x = left + int(3 / maximum * (right - left))
    draw.line(
        (threshold_x, top - 12, threshold_x, top + row_height * len(ordered) - 25),
        fill="#D32F2F",
        width=4,
    )
    draw.text((threshold_x + 8, top - 46), "复核线 3 件", font=font(20), fill="#D32F2F")

    for index, row in enumerate(ordered.itertuples(index=False)):
        y = top + index * row_height
        units = int(row.total_units)
        label = PRODUCT_NAME_ZH.get(row.product_name, row.product_name)
        is_risk = units < 3
        color = "#D32F2F" if is_risk else "#2E7D32"
        status = "潜在库存积压风险" if is_risk else "需求相对较高"
        width = int(units / maximum * (right - left))
        draw.text((40, y + 22), label, font=font(26), fill="#172033")
        draw.rounded_rectangle(
            (left, y + 12, left + width, y + 72), radius=11, fill=color
        )
        draw.text(
            (left + width + 14, y + 24),
            f"{units} 件｜{status}",
            font=font(21),
            fill=color,
        )

    draw.text(
        (125, 845),
        "重要说明：原始数据没有当前库存量，本图只能提示低需求风险，不能确认实际库存积压",
        font=font(21),
        fill="#596579",
    )
    path = CHART_DIR / "low_demand_overstock_risk.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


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
    """汇总预测、保存 CSV，并生成未来 7 天销量与销售额图表。"""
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
    units_ordered = summary.sort_values("forecast_7_day_units")
    units_chart = create_forecast_units_alert_chart(units_ordered)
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
    print(f"已生成：{units_chart}")
    return chart


def create_forecast_units_alert_chart(summary: pd.DataFrame) -> Path:
    """展示预计销量，并提醒对高需求产品提前核查库存与补货条件。"""
    image = Image.new("RGB", (1700, 930), "white")
    draw = ImageDraw.Draw(image)
    title = "未来 7 天预计销量与热销补货提醒"
    title_box = draw.textbbox((0, 0), title, font=font(40))
    draw.text(((1700 - title_box[2]) / 2, 40), title, font=font(40), fill="#172033")
    draw.text(
        (185, 110),
        "预计销量达到 8 件：标记为热销关注，并提醒提前核查库存与补货周期",
        font=font(22),
        fill="#596579",
    )

    left, top, right, row_height = 420, 180, 1340, 125
    maximum = max(float(summary["forecast_7_day_units"].max()), 8) * 1.15
    threshold_x = left + int(8 / maximum * (right - left))
    draw.line(
        (threshold_x, top - 12, threshold_x, top + row_height * len(summary) - 25),
        fill="#EF6C00",
        width=4,
    )
    draw.text((threshold_x + 8, top - 46), "热销关注线 8 件", font=font(19), fill="#EF6C00")

    for index, row in enumerate(summary.itertuples(index=False)):
        y = top + index * row_height
        units = float(row.forecast_7_day_units)
        is_hot = units >= 8
        color = "#EF6C00" if is_hot else "#1976D2"
        status = "热销关注｜提前核查库存与补货" if is_hot else "常规关注"
        width = int(units / maximum * (right - left))
        draw.text((35, y + 22), row.product_name_zh, font=font(25), fill="#172033")
        draw.rounded_rectangle(
            (left, y + 12, left + width, y + 72), radius=11, fill=color
        )
        draw.text(
            (left + width + 12, y + 24),
            f"{units:.2f} 件｜{status}",
            font=font(19),
            fill=color,
        )

    draw.text(
        (115, 865),
        "提醒不代表已发生缺货；原始数据没有当前库存量，正式补货前必须核对真实库存和交付周期",
        font=font(21),
        fill="#596579",
    )
    path = CHART_DIR / "forecast_7_day_units_by_product.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def write_results_preview(charts: list[Path], forecast_chart: Path) -> Path:
    """生成一个 Markdown 预览页，方便直接查看运行产生的图片。"""
    preview = """# 零售分析与销售预测图片

## 各门店销售额

![各门店销售额](charts/revenue_by_store.png)

## 各产品销售数量

![各产品销售数量](charts/units_by_product.png)

## 低需求产品潜在库存积压风险

![低需求产品潜在库存积压风险](charts/low_demand_overstock_risk.png)

## 未来 7 天销售额预测

![未来 7 天销售额预测](charts/forecast_7_day_revenue_by_product.png)

## 未来 7 天预计销量

![未来 7 天预计销量](charts/forecast_7_day_units_by_product.png)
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
    products, sales, stores = load_and_validate()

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

    show_step(5, "建立未来 7 天销售基线预测")
    forecast, mae = build_sales_forecast(products, sales)
    forecast_chart = summarize_and_chart_forecast(forecast, mae)
    print(f"已生成：{forecast_chart}")

    preview = write_results_preview(charts, forecast_chart)
    print(f"图片预览页面：{preview}")

    show_step(6, "演示完成")
    print("本次演示已完成数据验证、SQL、Pandas、列表/字典、图表和预测。")
    print(f"预测图片保存位置：{forecast_chart.resolve()}")
    print(f"请打开图片预览页面：{preview.resolve()}")
    print("重要说明：预测仅用于展示方法，不代表高可信商业预测。")


if __name__ == "__main__":
    main()
