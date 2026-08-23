"""
零售数据分析与销售预测 - 单文件课堂演示版

运行方式：
    python src/retail_pipeline_demo.py

本文件从上到下演示：
CSV → 数据验证 → SQLite/SQL → Pandas → 列表/字典
→ 描述性分析 → PNG 图表 → 未来 7 天基线预测
"""

from __future__ import annotations

import math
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

# PIL 不捆绑中日韩字体，其默认字体会把中文渲染成空心方框，因此必须显式指定字体文件。
# 按 Linux / macOS / Windows 依次探测，保证在任意平台都能直接运行。
FONT_CANDIDATES = (
    Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/arphic/uming.ttc"),
    Path("/System/Library/Fonts/STHeiti Light.ttc"),
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
)

# 判定阈值统一在此声明：图表文案与判定逻辑共用同一个常量，避免两处不同步。
SLOW_MOVER_UNIT_THRESHOLD = 3
HOT_SELLER_UNIT_THRESHOLD = 8

# 多系列折线图与饼图按顺序取用的配色。
SERIES_COLORS = ("#1E88E5", "#D81B60", "#43A047", "#FB8C00", "#8E24AA")

PRODUCT_NAME_ZH = {
    "Wireless Headphones": "无线耳机",
    "Bluetooth Speaker": "蓝牙音箱",
    "Office Chair": "办公椅",
    "Laptop Charger": "笔记本电脑充电器",
    "Desk Lamp": "台灯",
}
CATEGORY_NAME_ZH = {
    "Electronics": "电子产品",
    "Furniture": "家具",
}
STORE_NAME_ZH = {
    "Chicago": "芝加哥",
    "New York": "纽约",
    "Los Angeles": "洛杉矶",
}


def show_step(number: int, title: str) -> None:
    """在控制台中清楚显示演示步骤。"""
    print(f"\n{'=' * 70}\n步骤 {number}：{title}\n{'=' * 70}")


def resolve_font_path() -> Path:
    """返回第一个存在的中文字体路径；全部缺失时给出可操作的安装提示。"""
    for candidate in FONT_CANDIDATES:
        if candidate.exists():
            return candidate
    tried = "\n  ".join(str(path) for path in FONT_CANDIDATES)
    raise FileNotFoundError(
        "未找到可用的中文字体，图表中的中文会显示为空心方框。\n"
        "Linux 请安装：sudo apt-get install fonts-wqy-zenhei\n"
        "或把本机的中文字体路径加入 FONT_CANDIDATES。已尝试：\n  " + tried
    )


FONT_PATH = resolve_font_path()


def font(size: int) -> ImageFont.FreeTypeFont:
    """加载支持中文的字体。"""
    return ImageFont.truetype(str(FONT_PATH), size)


# =============================================================================
# 1. 读取并验证原始 CSV
# =============================================================================

def load_and_validate() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """读取三张关系表并检查字段、主键、外键和销售金额。"""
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
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """建立内存数据库，执行三表连接、门店 KPI 与类目 KPI 查询。"""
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

    # SQL 查询 2：使用 GROUP BY 计算门店 KPI，与 02_queries.sql 的 store_kpis 保持一致。
    # monthly_rent 只随结果带出以固定统计口径：它是月度固定成本，不能扣进本期销售毛利。
    store_sql = """
    SELECT
        st.store_id,
        st.store_location,
        st.monthly_rent,
        COUNT(s.sale_id) AS transaction_count,
        SUM(s.quantity) AS total_units,
        ROUND(SUM(s.total_amount), 2) AS total_revenue,
        ROUND(AVG(s.total_amount), 2) AS average_sale_value,
        ROUND(SUM(s.total_amount - p.cost_price * s.quantity), 2) AS estimated_profit
    FROM sales AS s
    JOIN products AS p ON s.product_id = p.product_id
    JOIN stores AS st ON s.store_id = st.store_id
    GROUP BY st.store_id, st.store_location, st.monthly_rent
    ORDER BY total_revenue DESC;
    """

    # SQL 查询 3：按产品类目汇总营收与估算毛利率，NULLIF 防止营收为零时除零。
    category_sql = """
    SELECT
        p.category,
        SUM(s.quantity) AS total_units,
        ROUND(SUM(s.total_amount), 2) AS total_revenue,
        ROUND(SUM(s.total_amount - p.cost_price * s.quantity), 2) AS estimated_profit,
        ROUND(
            100.0 * SUM(s.total_amount - p.cost_price * s.quantity)
            / NULLIF(SUM(s.total_amount), 0),
            2
        ) AS estimated_margin_pct
    FROM sales AS s
    JOIN products AS p ON s.product_id = p.product_id
    GROUP BY p.category
    ORDER BY total_revenue DESC;
    """

    detail = pd.read_sql_query(detail_sql, connection, parse_dates=["sale_date"])
    store_kpis = pd.read_sql_query(store_sql, connection)
    category_kpis = pd.read_sql_query(category_sql, connection)
    connection.close()

    print("SQL 三表连接结果（前 5 行）：")
    print(detail.head().to_string(index=False))
    print("\n门店 KPI：")
    print(store_kpis.to_string(index=False))
    print("\n类目 KPI：")
    print(category_kpis.to_string(index=False))
    return detail, store_kpis, category_kpis


# =============================================================================
# 3. Pandas 分析 + 列表和字典
# =============================================================================

def analyze_with_pandas(
    detail: pd.DataFrame,
    store_frame: pd.DataFrame,
    products: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, int], list[dict], list[dict]]:
    """使用 Pandas 聚合，再显式建立字典和字典列表。"""
    sold = detail.groupby(["product_name", "category"], as_index=False).agg(
        total_units=("quantity", "sum"), total_revenue=("total_amount", "sum")
    )
    # 以产品全集为基准左连接：detail 来自 INNER JOIN，零销量产品不在其中，
    # 若直接聚合 detail，销量为 0 的产品会被整体漏掉，而它才是最严重的滞销品。
    product_summary = (
        products[["product_name", "category"]]
        .merge(sold, on=["product_name", "category"], how="left")
        .fillna({"total_units": 0, "total_revenue": 0.0})
        .astype({"total_units": "int64"})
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
        if units < SLOW_MOVER_UNIT_THRESHOLD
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
    category_kpis: pd.DataFrame,
) -> list[Path]:
    """根据 Pandas 汇总结果生成四张描述性分析 PNG。"""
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
    category_chart = create_category_revenue_pie_chart(category_kpis)
    return [store_chart, product_chart, warning_chart, category_chart]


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
        f"判断依据：同期销量低于 {SLOW_MOVER_UNIT_THRESHOLD} 件标记为潜在风险",
        font=font(23),
        fill="#596579",
    )

    left, top, right, row_height = 430, 175, 1370, 125
    maximum = (
        max(float(ordered["total_units"].max()), SLOW_MOVER_UNIT_THRESHOLD) * 1.18
    )
    threshold_x = left + int(SLOW_MOVER_UNIT_THRESHOLD / maximum * (right - left))
    draw.line(
        (threshold_x, top - 12, threshold_x, top + row_height * len(ordered) - 25),
        fill="#D32F2F",
        width=4,
    )
    draw.text(
        (threshold_x + 8, top - 46),
        f"复核线 {SLOW_MOVER_UNIT_THRESHOLD} 件",
        font=font(20),
        fill="#D32F2F",
    )

    for index, row in enumerate(ordered.itertuples(index=False)):
        y = top + index * row_height
        units = int(row.total_units)
        label = PRODUCT_NAME_ZH.get(row.product_name, row.product_name)
        is_risk = units < SLOW_MOVER_UNIT_THRESHOLD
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
    return [store_chart, product_chart]


def create_category_revenue_pie_chart(category_kpis: pd.DataFrame) -> Path:
    """用饼图呈现各类目营收占比，图例同时给出毛利额与毛利率。"""
    ordered = category_kpis.sort_values("total_revenue", ascending=False)
    total_revenue = float(ordered["total_revenue"].sum())
    image = Image.new("RGB", (1600, 900), "white")
    draw = ImageDraw.Draw(image)
    title = "各产品类目营收占比与毛利率"
    title_box = draw.textbbox((0, 0), title, font=font(40))
    draw.text(((1600 - title_box[2]) / 2, 45), title, font=font(40), fill="#172033")
    draw.text(
        (105, 115),
        "毛利口径：营收 − 商品成本（cost_price × quantity），不含门店月租等固定成本",
        font=font(22),
        fill="#596579",
    )

    center_x, center_y, radius = 470, 500, 235
    box = (center_x - radius, center_y - radius, center_x + radius, center_y + radius)
    start_angle = -90.0
    for index, row in enumerate(ordered.itertuples(index=False)):
        share = float(row.total_revenue) / total_revenue if total_revenue else 0.0
        end_angle = start_angle + share * 360.0
        color = SERIES_COLORS[index % len(SERIES_COLORS)]
        draw.pieslice(box, start_angle, end_angle, fill=color, outline="white", width=5)

        # 百分比标签画在扇区中线上，靠内避免压到边缘。
        mid_radians = math.radians((start_angle + end_angle) / 2.0)
        label = f"{share * 100:.1f}%"
        label_box = draw.textbbox((0, 0), label, font=font(30))
        draw.text(
            (
                center_x + radius * 0.6 * math.cos(mid_radians) - label_box[2] / 2,
                center_y + radius * 0.6 * math.sin(mid_radians) - label_box[3] / 2,
            ),
            label,
            font=font(30),
            fill="white",
        )
        start_angle = end_angle

    legend_x, legend_y = 880, 300
    for index, row in enumerate(ordered.itertuples(index=False)):
        y = legend_y + index * 130
        color = SERIES_COLORS[index % len(SERIES_COLORS)]
        name = CATEGORY_NAME_ZH.get(row.category, row.category)
        draw.rounded_rectangle((legend_x, y, legend_x + 30, y + 30), radius=6, fill=color)
        draw.text((legend_x + 48, y - 2), name, font=font(30), fill="#172033")
        draw.text(
            (legend_x + 48, y + 42),
            f"营收 ${float(row.total_revenue):,.2f}｜销量 {int(row.total_units)} 件",
            font=font(22),
            fill="#596579",
        )
        draw.text(
            (legend_x + 48, y + 76),
            f"估算毛利 ${float(row.estimated_profit):,.2f}"
            f"｜毛利率 {float(row.estimated_margin_pct):.2f}%",
            font=font(22),
            fill=color,
        )

    draw.text(
        (105, 845),
        "占比按营收计算；毛利率高的类目营收未必高，扩品前需同时看两个维度",
        font=font(21),
        fill="#596579",
    )
    path = CHART_DIR / "revenue_share_by_category.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


# =============================================================================
# 5. 未来 7 天销售基线预测
# =============================================================================

def build_sales_forecast(
    products: pd.DataFrame,
    sales: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """补齐零销量日期，执行一次回测并生成未来 7 天预测。

    返回 (未来 7 天逐日预测, 历史逐日实际格网, 回测 MAE)。
    历史格网一并返回，供折线图把实际与预测画在同一条时间轴上。
    """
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

    # 历史段也补上中文名与逐日销售额，折线图两张图分别用得到。
    history = daily.copy()
    history["product_name_zh"] = history["product_name"].map(PRODUCT_NAME_ZH)
    history["revenue"] = history["quantity"] * history["retail_price"]
    return forecast, history, mae


def summarize_and_chart_forecast(
    forecast: pd.DataFrame,
    history: pd.DataFrame,
    mae: float,
) -> list[Path]:
    """汇总预测、保存 CSV，并生成销量与销售额两张时序折线图。"""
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

    units_chart = create_forecast_trend_chart(history, forecast, summary, "units")
    revenue_chart = create_forecast_trend_chart(history, forecast, summary, "revenue")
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
    return [units_chart, revenue_chart]


def create_forecast_trend_chart(
    history: pd.DataFrame,
    forecast: pd.DataFrame,
    summary: pd.DataFrame,
    metric: str,
) -> Path:
    """把历史实际与未来 7 天预测画在同一条时间轴上。
    return chart

    metric 取 "units" 或 "revenue"，两个口径复用同一套绘图逻辑。
    """
    is_units = metric == "units"
    history_column = "quantity" if is_units else "revenue"
    forecast_column = "forecast_daily_units" if is_units else "forecast_revenue"
    total_column = "forecast_7_day_units" if is_units else "forecast_7_day_revenue"

    history_pivot = history.pivot_table(
        index="sale_date", columns="product_name_zh", values=history_column
    ).sort_index()
    forecast_pivot = forecast.pivot_table(
        index="forecast_date", columns="product_name_zh", values=forecast_column
    ).sort_index()

    x_labels = [date.strftime("%m-%d") for date in history_pivot.index] + [
        date.strftime("%m-%d") for date in forecast_pivot.index
    ]
    split_index = len(history_pivot.index)

    # 图例按 7 天累计值从高到低排序，颜色也按这个顺序分配，便于对照排名。
    ranked = summary.sort_values(total_column, ascending=False)
    series: list[dict] = []
    for index, row in enumerate(ranked.itertuples(index=False)):
        name = row.product_name_zh
        total = float(getattr(row, total_column))
        color = SERIES_COLORS[index % len(SERIES_COLORS)]
        if is_units:
            is_hot = total >= HOT_SELLER_UNIT_THRESHOLD
            status = "热销关注｜提前核查库存" if is_hot else "常规关注"
            legend = f"7 天累计 {total:.2f} 件｜{status}"
            legend_color = "#EF6C00" if is_hot else "#596579"
        else:
            legend = f"7 天累计 ${total:,.2f}"
            legend_color = "#596579"
        series.append(
            {
                "名称": name,
                "值": [float(value) for value in history_pivot[name]]
                + [float(value) for value in forecast_pivot[name]],
                "颜色": color,
                "图例": legend,
                "图例颜色": legend_color,
            }
        )

    if is_units:
        title = "各产品日销量：历史实际与未来 7 天基线预测"
        axis_format = "{:.1f}"
        output_name = "charts/forecast_7_day_units_by_product.png"
        note = (
            f"7 天累计预计销量达到 {HOT_SELLER_UNIT_THRESHOLD} 件标记为热销关注；"
            "提醒不代表已发生缺货，补货前必须核对真实库存与交付周期"
        )
    else:
        title = "各产品日销售额：历史实际与未来 7 天基线预测"
        axis_format = "${:,.0f}"
        output_name = "charts/forecast_7_day_revenue_by_product.png"
        note = "销售额 = 预测销量 × 零售价；单价差异会让销售额排名与销量排名不同"

    subtitle = (
        f"左侧 {split_index} 天为实际值（实线），右侧 7 天为基线预测（虚线）。"
        "预测值在 7 天内恒定，因为基线模型只做水平外推"
    )
    return draw_multi_series_line_chart(
        x_labels=x_labels,
        split_index=split_index,
        series=series,
        title=title,
        subtitle=subtitle,
        axis_format=axis_format,
        output_name=output_name,
        note=note,
    )


def draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    start: tuple[float, float],
    end: tuple[float, float],
    fill: str,
    width: int = 3,
    dash: int = 14,
    gap: int = 10,
) -> None:
    """PIL 没有虚线支持，按固定间隔切成短线段模拟。"""
    x1, y1 = start
    x2, y2 = end
    length = math.hypot(x2 - x1, y2 - y1)
    if length == 0:
        return
    position = 0.0
    while position < length:
        segment_end = min(position + dash, length)
        draw.line(
            (
                x1 + (x2 - x1) * position / length,
                y1 + (y2 - y1) * position / length,
                x1 + (x2 - x1) * segment_end / length,
                y1 + (y2 - y1) * segment_end / length,
            ),
            fill=fill,
            width=width,
        )
        position += dash + gap


def draw_multi_series_line_chart(
    x_labels: list[str],
    split_index: int,
    series: list[dict],
    title: str,
    subtitle: str,
    axis_format: str,
    output_name: str,
    note: str,
) -> Path:
    """生成中文多系列折线图：split_index 之前画实线，之后画虚线。"""
    if len(x_labels) < 2 or not series:
        raise ValueError("折线图至少需要两个时间点和一个数据系列")

    image = Image.new("RGB", (1800, 930), "white")
    draw = ImageDraw.Draw(image)
    title_box = draw.textbbox((0, 0), title, font=font(40))
    draw.text(((1800 - title_box[2]) / 2, 38), title, font=font(40), fill="#172033")
    subtitle_box = draw.textbbox((0, 0), subtitle, font=font(22))
    draw.text(
        ((1800 - subtitle_box[2]) / 2, 100), subtitle, font=font(22), fill="#596579"
    )

    plot_left, plot_right, plot_top, plot_bottom = 175, 1235, 220, 775
    step = (plot_right - plot_left) / (len(x_labels) - 1)
    maximum = max(max(item["值"]) for item in series) * 1.15 or 1.0

    def x_of(index: int) -> float:
        return plot_left + index * step

    def y_of(value: float) -> float:
        return plot_bottom - value / maximum * (plot_bottom - plot_top)

    # 网格线与纵轴刻度
    for level in range(5):
        value = maximum * level / 4
        y = y_of(value)
        draw.line((plot_left, y, plot_right, y), fill="#E4E8EF", width=2)
        label = axis_format.format(value)
        label_box = draw.textbbox((0, 0), label, font=font(19))
        draw.text(
            (plot_left - 18 - label_box[2], y - label_box[3] / 2 - 2),
            label,
            font=font(19),
            fill="#8A93A3",
        )
    draw.line((plot_left, plot_top, plot_left, plot_bottom), fill="#B7BEC9", width=2)
    draw.line(
        (plot_left, plot_bottom, plot_right, plot_bottom), fill="#B7BEC9", width=2
    )

    # 横轴刻度
    for index, label in enumerate(x_labels):
        x = x_of(index)
        draw.line((x, plot_bottom, x, plot_bottom + 8), fill="#B7BEC9", width=2)
        label_box = draw.textbbox((0, 0), label, font=font(19))
        draw.text(
            (x - label_box[2] / 2, plot_bottom + 16), label, font=font(19), fill="#596579"
        )

    # 历史与预测的分界线，画在最后一个实际点与第一个预测点之间
    split_x = x_of(split_index - 1) + step / 2
    draw_dashed_line(
        draw,
        (split_x, plot_top - 24),
        (split_x, plot_bottom),
        "#9AA3B2",
        width=2,
        dash=9,
        gap=7,
    )
    left_tag = "← 历史实际"
    right_tag = "基线预测 →"
    left_box = draw.textbbox((0, 0), left_tag, font=font(21))
    draw.text(
        (split_x - 16 - left_box[2], plot_top - 46), left_tag, font=font(21), fill="#596579"
    )
    draw.text((split_x + 16, plot_top - 46), right_tag, font=font(21), fill="#EF6C00")

    # 折线本体：实际段实线加实心圆点，预测段虚线加空心圆点
    for item in series:
        values = item["值"]
        color = item["颜色"]
        for index in range(len(values) - 1):
            start = (x_of(index), y_of(values[index]))
            end = (x_of(index + 1), y_of(values[index + 1]))
            if index + 1 <= split_index - 1:
                draw.line((*start, *end), fill=color, width=4)
            else:
                draw_dashed_line(draw, start, end, color, width=4)
        for index, value in enumerate(values):
            x, y = x_of(index), y_of(value)
            if index <= split_index - 1:
                draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=color)
            else:
                draw.ellipse(
                    (x - 5, y - 5, x + 5, y + 5), fill="white", outline=color, width=3
                )

    # 图例：按 7 天累计值排名，与折线颜色一一对应
    legend_x, legend_y = 1295, 250
    for index, item in enumerate(series):
        y = legend_y + index * 74
        draw.rounded_rectangle(
            (legend_x, y + 4, legend_x + 28, y + 26), radius=6, fill=item["颜色"]
        )
        draw.text((legend_x + 44, y), item["名称"], font=font(24), fill="#172033")
        draw.text(
            (legend_x + 44, y + 34), item["图例"], font=font(19), fill=item["图例颜色"]
        )

    note_box = draw.textbbox((0, 0), note, font=font(21))
    draw.text(((1800 - note_box[2]) / 2, 878), note, font=font(21), fill="#596579")
    path = OUTPUT_DIR / output_name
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

## 各产品类目营收占比与毛利率

![各产品类目营收占比与毛利率](charts/revenue_share_by_category.png)

## 日销量趋势：历史实际与未来 7 天预测

![日销量趋势](charts/forecast_7_day_units_by_product.png)

## 日销售额趋势：历史实际与未来 7 天预测

![日销售额趋势](charts/forecast_7_day_revenue_by_product.png)
## 未来 7 天销售额预测

![未来 7 天销售额预测](charts/forecast_7_day_revenue_by_product.png)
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
    detail, store_frame, category_kpis = run_sql_pipeline(products, sales, stores)

    show_step(3, "使用 Pandas、列表和字典分析数据")
    product_summary, product_quantity, store_kpis, slow_movers = analyze_with_pandas(
        detail, store_frame, products
    )

    show_step(4, "生成描述性分析图表")
    charts = create_analysis_charts(product_summary, store_kpis, category_kpis)
    for chart in charts:
        print(f"已生成：{chart}")

    show_step(5, "建立未来 7 天销售基线预测")
    forecast, history, mae = build_sales_forecast(products, sales)
    forecast_charts = summarize_and_chart_forecast(forecast, history, mae)
    for chart in forecast_charts:
        print(f"已生成：{chart}")

    preview = write_results_preview(charts, forecast_charts)
    print(f"图片预览页面：{preview}")

    show_step(6, "演示完成")
    print("本次演示已完成数据验证、SQL、Pandas、列表/字典、图表和预测。")
    print(f"请打开图片预览页面：{preview.resolve()}")
    print("重要说明：预测仅用于展示方法，不代表高可信商业预测。")


if __name__ == "__main__":
    main()
