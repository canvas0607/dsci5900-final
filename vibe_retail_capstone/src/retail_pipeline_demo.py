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
SPARSE_SALES_DAY_MAX = 1
MIN_STORE_TRANSACTIONS = 2
FORECAST_DAYS = 7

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
CATEGORY_NAME_ZH = {
    "Electronics": "电子产品",
    "Furniture": "家具",
}
PRODUCT_COLORS = {
    "无线耳机": "#1E88E5",
    "蓝牙音箱": "#43A047",
    "笔记本电脑充电器": "#FB8C00",
    "办公椅": "#8E24AA",
    "台灯": "#E53935",
}


def show_step(number: int, title: str) -> None:
    """在控制台中清楚显示演示步骤。"""
    print(f"\n{'=' * 70}\n步骤 {number}：{title}\n{'=' * 70}")


def font(size: int) -> ImageFont.FreeTypeFont:
    """加载支持中文的字体。"""
    return ImageFont.truetype(str(FONT_PATH), size)


def zh_product(name: str) -> str:
    return PRODUCT_NAME_ZH.get(name, name)


def zh_store(name: str) -> str:
    return STORE_NAME_ZH.get(name, name)


def zh_category(name: str) -> str:
    return CATEGORY_NAME_ZH.get(name, name)


def money(value: float) -> str:
    return f"${value:,.2f}"


# =============================================================================
# 1. 读取并验证原始 CSV
# =============================================================================

def load_and_validate() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """读取三张关系表并检查主键、外键、数量和挂牌价金额。"""
    products = pd.read_csv(DATA_DIR / "products.csv")
    sales = pd.read_csv(DATA_DIR / "sales.csv", parse_dates=["sale_date"])
    stores = pd.read_csv(DATA_DIR / "stores.csv")

    assert products["product_id"].is_unique, "产品编号存在重复"
    assert stores["store_id"].is_unique, "门店编号存在重复"
    assert sales["sale_id"].is_unique, "销售编号存在重复"
    assert set(sales["product_id"]).issubset(set(products["product_id"])), "存在未知产品"
    assert set(sales["store_id"]).issubset(set(stores["store_id"])), "存在未知门店"
    assert (sales["quantity"] > 0).all(), "销售数量必须为正数"

    # 核对销售金额：当前样本按无折扣挂牌价核验。
    amount_check = sales.merge(
        products[["product_id", "retail_price"]], on="product_id"
    )
    expected = amount_check["quantity"] * amount_check["retail_price"]
    assert (expected.sub(amount_check["total_amount"]).abs() < 0.01).all(), "销售金额错误"

    print(f"产品：{len(products)} 种；门店：{len(stores)} 家；销售记录：{len(sales)} 笔")
    print("数据质量检查：通过（金额核验假设无折扣）")
    return products, sales, stores


# =============================================================================
# 2. SQLite 建库与 SQL 提取
# =============================================================================

def run_sql_pipeline(
    products: pd.DataFrame,
    sales: pd.DataFrame,
    stores: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, int, int]:
    """建立内存数据库，执行明细、门店 KPI 和成交稀疏查询。"""
    connection = sqlite3.connect(":memory:")
    products.to_sql("products", connection, index=False)
    stores.to_sql("stores", connection, index=False)
    sales.assign(sale_date=sales["sale_date"].dt.strftime("%Y-%m-%d")).to_sql(
        "sales", connection, index=False
    )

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

    store_sql = """
    SELECT
        st.store_id,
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
    store_count_sql = """
    SELECT COUNT(DISTINCT store_id) AS store_count FROM sales;
    """

    sparse_sql = """
    SELECT
        p.product_id,
        p.product_name,
        p.category,
        COALESCE(SUM(s.quantity), 0) AS total_units,
        COUNT(DISTINCT s.sale_date) AS days_with_sales
    FROM products AS p
    LEFT JOIN sales AS s
        ON p.product_id = s.product_id
    GROUP BY p.product_id, p.product_name, p.category
    HAVING COUNT(DISTINCT s.sale_date) <= 1
    ORDER BY days_with_sales, total_units, p.product_name;
    """

    detail = pd.read_sql_query(detail_sql, connection, parse_dates=["sale_date"])
    store_kpis = pd.read_sql_query(store_sql, connection)
    n_before = int(pd.read_sql_query(store_count_sql, connection).iloc[0, 0])
    sparse_sql_hits = pd.read_sql_query(sparse_sql, connection)
    connection.close()

    n_after = len(store_kpis)
    print(
        f"HAVING 交易数>={MIN_STORE_TRANSACTIONS}：过滤前 {n_before} 家，过滤后 {n_after} 家"
    )
    if n_before == n_after:
        print("说明：当前样本中所有门店都达到最小交易数，该过滤没有改变门店名单。")

    print("SQL 三表连接结果（前 5 行）：")
    print(detail.head().to_string(index=False))
    print("\n门店 KPI：")
    print(store_kpis.to_string(index=False))
    print("\nSQL LEFT JOIN 成交稀疏产品（有销售天数<=1，含从未成交）：")
    print(sparse_sql_hits.to_string(index=False) if not sparse_sql_hits.empty else "无")
    return detail, store_kpis, sparse_sql_hits, n_before, n_after


# =============================================================================
# 3. Pandas 分析 + 列表和字典
# =============================================================================

def analyze_with_pandas(
    products: pd.DataFrame,
    detail: pd.DataFrame,
    store_frame: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, int], list[dict], list[dict], pd.DataFrame]:
    """使用 Pandas 聚合，再显式建立字典和字典列表。"""
    product_summary = (
        products.merge(
            detail.groupby("product_id", as_index=False).agg(
                total_units=("quantity", "sum"),
                total_revenue=("total_amount", "sum"),
            ),
            on="product_id",
            how="left",
        )
        .fillna({"total_units": 0, "total_revenue": 0})
        .sort_values("total_units", ascending=False)
    )
    product_summary["total_units"] = product_summary["total_units"].astype(int)

    product_quantity: dict[str, int] = {
        zh_product(row.product_name): int(row.total_units)
        for row in product_summary.itertuples(index=False)
    }

    max_sale_idx = detail.groupby("store_id")["total_amount"].idxmax()
    max_sales = detail.loc[max_sale_idx, ["store_id", "product_name", "total_amount"]]
    max_sales = max_sales.rename(
        columns={"product_name": "largest_product", "total_amount": "largest_sale"}
    )
    store_enriched = store_frame.merge(max_sales, on="store_id", how="left")
    store_enriched["largest_share"] = (
        store_enriched["largest_sale"] / store_enriched["total_revenue"]
    )

    store_kpi_list: list[dict] = []
    for row in store_enriched.itertuples(index=False):
        store_kpi_list.append(
            {
                "门店": zh_store(row.store_location),
                "销售额": float(row.total_revenue),
                "销量": int(row.total_units),
                "交易数": int(row.transaction_count),
                "平均单笔销售额": float(row.average_sale_value),
                "估算毛利润": float(row.estimated_profit),
                "最大一笔销售额": float(row.largest_sale),
                "最大一笔占比": round(float(row.largest_share) * 100, 1),
                "最大一笔产品": zh_product(row.largest_product),
            }
        )
    store_kpi_list = sorted(
        store_kpi_list, key=lambda item: item["销售额"], reverse=True
    )

    calendar_days = int(
        (detail["sale_date"].max() - detail["sale_date"].min()).days + 1
    )
    daily = detail.groupby(["product_id", "sale_date"], as_index=False).agg(
        quantity=("quantity", "sum")
    )
    days_with_sales = daily.groupby("product_id")["sale_date"].nunique()
    max_day_units = daily.groupby("product_id")["quantity"].max()
    demand_profile = products.merge(
        product_summary[["product_id", "total_units", "total_revenue"]],
        on="product_id",
        how="left",
    )
    demand_profile["days_with_sales"] = (
        demand_profile["product_id"].map(days_with_sales).fillna(0).astype(int)
    )
    demand_profile["zero_sales_days"] = (
        calendar_days - demand_profile["days_with_sales"]
    )
    demand_profile["max_day_units"] = (
        demand_profile["product_id"].map(max_day_units).fillna(0)
    )
    demand_profile["single_day_all_volume"] = (
        (demand_profile["days_with_sales"] <= 1)
        & (demand_profile["total_units"] > 0)
    )
    demand_profile["product_name_zh"] = demand_profile["product_name"].map(zh_product)
    demand_profile["category_zh"] = demand_profile["category"].map(zh_category)

    sparse_movers: list[dict] = [
        {
            "产品": zh_product(row.product_name),
            "类别": zh_category(row.category),
            "销量": int(row.total_units),
            "有销售天数": int(row.days_with_sales),
            "零销天数": int(row.zero_sales_days),
            "单日贡献全部销量": "是" if bool(row.single_day_all_volume) else "否",
            "标记": "样本期内成交稀疏",
        }
        for row in demand_profile.itertuples(index=False)
        if int(row.days_with_sales) <= SPARSE_SALES_DAY_MAX
    ]

    print("产品销量字典：", product_quantity)
    print("门店指标字典列表：", store_kpi_list)
    print("成交稀疏产品列表：", sparse_movers)
    return product_summary, product_quantity, store_kpi_list, sparse_movers, demand_profile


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
    row_height = min(150, 600 // max(len(labels), 1))
    maximum = max(values) * 1.18 if values else 1
    if maximum == 0:
        maximum = 1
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


def draw_store_revenue_by_product(
    detail: pd.DataFrame,
    store_kpis: list[dict],
    output_name: str,
) -> Path:
    """按产品堆叠门店销售额，展示构成而不是门店能力。"""
    image = Image.new("RGB", (1600, 900), "white")
    draw = ImageDraw.Draw(image)
    title = "各门店销售额构成（按产品）"
    title_box = draw.textbbox((0, 0), title, font=font(42))
    draw.text(((1600 - title_box[2]) / 2, 36), title, font=font(42), fill="#172033")

    composition = (
        detail.groupby(["store_location", "product_name"], as_index=False)
        .agg(revenue=("total_amount", "sum"))
    )
    composition["门店"] = composition["store_location"].map(zh_store)
    composition["产品"] = composition["product_name"].map(zh_product)
    products = list(PRODUCT_NAME_ZH.values())
    stores = [item["门店"] for item in reversed(store_kpis)]
    totals = {item["门店"]: item["销售额"] for item in store_kpis}
    maximum = max(totals.values()) * 1.18 if totals else 1

    legend_x = 80
    for product in products:
        draw.rounded_rectangle(
            (legend_x, 100, legend_x + 22, 122), radius=4, fill=PRODUCT_COLORS[product]
        )
        draw.text((legend_x + 30, 98), product, font=font(20), fill="#172033")
        legend_x += 260

    left, top, right = 220, 170, 1420
    row_height = 150
    for index, store in enumerate(stores):
        y = top + index * row_height
        draw.text((40, y + 28), store, font=font(27), fill="#172033")
        x = left
        for product in products:
            match = composition[
                (composition["门店"] == store) & (composition["产品"] == product)
            ]
            value = float(match["revenue"].iloc[0]) if not match.empty else 0.0
            if value <= 0:
                continue
            width = max(int(value / maximum * (right - left)), 2)
            draw.rectangle(
                (x, y + 12, x + width, y + 88), fill=PRODUCT_COLORS[product]
            )
            if width >= 90:
                draw.text(
                    (x + 8, y + 34),
                    money(value),
                    font=font(18),
                    fill="#FFFFFF",
                )
            x += width
        draw.text((x + 16, y + 34), money(totals[store]), font=font(24), fill="#172033")
        extra = next(item for item in store_kpis if item["门店"] == store)
        caption = (
            f"{extra['交易数']} 笔；最大一笔 {extra['最大一笔产品']} "
            f"{money(extra['最大一笔销售额'])}，占 {extra['最大一笔占比']:.1f}%"
        )
        draw.text((left, y + 98), caption, font=font(18), fill="#596579")

    note = "柱内颜色是产品构成。样本量很小，不能据此判断门店经营能力或复制某家店的经验。"
    note_box = draw.textbbox((0, 0), note, font=font(20))
    draw.text(((1600 - note_box[2]) / 2, 845), note, font=font(20), fill="#596579")
    path = OUTPUT_DIR / output_name
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def create_analysis_charts(
    detail: pd.DataFrame,
    product_summary: pd.DataFrame,
    store_kpis: list[dict],
    sparse_movers: list[dict],
) -> list[Path]:
    """根据 Pandas 汇总结果生成门店构成图和产品销量图。"""
    store_chart = draw_store_revenue_by_product(
        detail, store_kpis, "charts/revenue_by_store.png"
    )
    sparse_names = {item["产品"] for item in sparse_movers}
    product_order = product_summary.sort_values("total_units")
    labels = []
    for name in product_order["product_name"]:
        label = zh_product(name)
        if label in sparse_names:
            label = f"{label}（稀疏）"
        labels.append(label)
    product_chart = draw_horizontal_bar_chart(
        labels=labels,
        values=[float(value) for value in product_order["total_units"]],
        title="各产品销售数量",
        value_format="{:.0f} 件",
        output_name="charts/units_by_product.png",
        note="稀疏标记依据有销售天数≤1，不是绝对件数，也不代表已经发生库存积压",
    )
    return [store_chart, product_chart]


# =============================================================================
# 5. 未来 7 天销售基线预测
# =============================================================================

def build_sales_forecast(
    products: pd.DataFrame,
    sales: pd.DataFrame,
    demand_profile: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, float, float]:
    """补齐零销量日期，比较回测基线，并外推未来约一周的常数日率。"""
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

    validation_date = daily["sale_date"].max()
    training = daily[daily["sale_date"] < validation_date]
    actual = daily[daily["sale_date"] == validation_date][["product_id", "quantity"]]
    prediction = training.groupby("product_id", as_index=False).agg(
        predicted=("quantity", "mean")
    )
    backtest = actual.merge(prediction, on="product_id")
    mae = float((backtest["quantity"] - backtest["predicted"]).abs().mean())
    mae_zero = float(backtest["quantity"].abs().mean())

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
    baseline = baseline.merge(
        demand_profile[
            [
                "product_id",
                "product_name_zh",
                "category_zh",
                "days_with_sales",
                "zero_sales_days",
                "single_day_all_volume",
                "total_units",
            ]
        ],
        on="product_id",
        how="left",
    )
    baseline["constant_daily_rate"] = True
    baseline["forecast_7_day_units"] = baseline["forecast_daily_units"] * FORECAST_DAYS
    baseline["forecast_7_day_revenue"] = (
        baseline["forecast_7_day_units"] * baseline["retail_price"]
    )
    baseline["order_units_point"] = baseline["forecast_7_day_units"].round().astype(int)
    baseline["order_units_low"] = (
        (baseline["forecast_7_day_units"] - FORECAST_DAYS * mae)
        .clip(lower=0)
        .round()
        .astype(int)
    )
    baseline["order_units_high"] = (
        (baseline["forecast_7_day_units"] + FORECAST_DAYS * mae).round().astype(int)
    )

    future_dates = pd.date_range(validation_date + pd.Timedelta(days=1), periods=FORECAST_DAYS)
    future = pd.MultiIndex.from_product(
        [future_dates, baseline["product_id"]],
        names=["forecast_date", "product_id"],
    ).to_frame(index=False)
    forecast = future.merge(baseline, on="product_id")
    forecast["forecast_revenue"] = (
        forecast["forecast_daily_units"] * forecast["retail_price"]
    )
    return forecast, baseline, mae, mae_zero


def summarize_and_chart_forecast(
    forecast: pd.DataFrame,
    baseline: pd.DataFrame,
    mae: float,
    mae_zero: float,
    sparse_movers: list[dict],
) -> Path:
    """保存预测 CSV，打印间歇需求对照，并生成一周外推图。"""
    display = baseline[
        [
            "product_id",
            "product_name_zh",
            "category_zh",
            "days_with_sales",
            "zero_sales_days",
            "single_day_all_volume",
            "forecast_daily_units",
            "forecast_7_day_units",
            "forecast_7_day_revenue",
            "order_units_point",
            "order_units_low",
            "order_units_high",
            "constant_daily_rate",
        ]
    ].copy()
    display["single_day_all_volume"] = display["single_day_all_volume"].map(
        lambda flag: "是" if bool(flag) else "否"
    )
    display[["forecast_daily_units", "forecast_7_day_units", "forecast_7_day_revenue"]] = (
        display[
            ["forecast_daily_units", "forecast_7_day_units", "forecast_7_day_revenue"]
        ].round(2)
    )

    daily_out = forecast[
        [
            "forecast_date",
            "product_id",
            "product_name",
            "product_name_zh",
            "retail_price",
            "all_mean",
            "recent_3_day_mean",
            "forecast_daily_units",
            "forecast_revenue",
            "constant_daily_rate",
        ]
    ].copy()
    daily_out[["forecast_daily_units", "forecast_revenue"]] = daily_out[
        ["forecast_daily_units", "forecast_revenue"]
    ].round(2)

    FORECAST_DIR.mkdir(parents=True, exist_ok=True)
    daily_out.to_csv(FORECAST_DIR / "forecast_next_7_days.csv", index=False)
    display.to_csv(FORECAST_DIR / "forecast_summary_by_product.csv", index=False)

    ordered = display.sort_values("forecast_7_day_revenue")
    chart = draw_horizontal_bar_chart(
        labels=list(ordered["product_name_zh"]),
        values=[float(value) for value in ordered["forecast_7_day_revenue"]],
        title="未来约一周各产品销售额日率外推",
        value_format="${:,.2f}",
        output_name="charts/forecast_7_day_revenue_by_product.png",
        note="教学型常数日率外推：历史仅 4 天，七个日期数值相同，不能直接用于采购",
    )

    print("未来约一周产品外推汇总（先汇总再四舍五入）：")
    print(display.sort_values("forecast_7_day_revenue", ascending=False).to_string(index=False))
    print(f"\n一步回测 MAE（训练期日均）：{mae:.2f} 件")
    print(f"对照基线 MAE（全零预测）：{mae_zero:.2f} 件")
    if mae_zero < mae:
        print("说明：当前样本上全零预测的误差更小，日率外推不能作为补货依据。")
    print(
        f"外推 {FORECAST_DAYS} 日销量：{display['forecast_7_day_units'].sum():.2f} 件；"
        f"销售额：{money(float(display['forecast_7_day_revenue'].sum()))}"
    )
    print("\n成交稀疏 vs 一周外推对照：")
    sparse_names = {item["产品"] for item in sparse_movers}
    compare = display[["product_name_zh", "days_with_sales", "zero_sales_days",
                       "single_day_all_volume", "forecast_7_day_units",
                       "order_units_low", "order_units_point", "order_units_high"]]
    compare = compare.copy()
    compare["成交稀疏"] = compare["product_name_zh"].isin(sparse_names).map(
        lambda flag: "是" if flag else "否"
    )
    print(compare.to_string(index=False))
    return chart


def markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    header = "| " + " | ".join(headers) + " |"
    align = "|" + "|".join(["---"] * len(headers)) + "|"
    body = "\n".join("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join([header, align, body])


def write_results_preview(
    store_kpis: list[dict],
    sparse_movers: list[dict],
    baseline: pd.DataFrame,
    mae: float,
    mae_zero: float,
) -> Path:
    """生成带表格的 Markdown 预览页，把门店构成、稀疏名单和预测放在一起。"""
    store_rows = [
        [
            item["门店"],
            str(item["交易数"]),
            str(item["销量"]),
            money(item["销售额"]),
            money(item["平均单笔销售额"]),
            f"{item['最大一笔产品']} {money(item['最大一笔销售额'])}（{item['最大一笔占比']:.1f}%）",
        ]
        for item in store_kpis
    ]
    if sparse_movers:
        sparse_rows = [
            [
                item["产品"],
                item["类别"],
                str(item["销量"]),
                str(item["有销售天数"]),
                str(item["零销天数"]),
                item["单日贡献全部销量"],
                item["标记"],
            ]
            for item in sparse_movers
        ]
    else:
        sparse_rows = [["无", "-", "-", "-", "-", "-", "-"]]

    forecast_view = baseline.sort_values("forecast_7_day_revenue", ascending=False)
    forecast_rows = [
        [
            zh_product(row.product_name),
            str(int(row.days_with_sales)),
            str(int(row.zero_sales_days)),
            "是" if bool(row.single_day_all_volume) else "否",
            f"{row.forecast_7_day_units:.2f}",
            f"{int(row.order_units_low)}–{int(row.order_units_high)}",
            money(float(row.forecast_7_day_revenue)),
        ]
        for row in forecast_view.itertuples(index=False)
    ]
    preview = f"""# 零售分析与销售预测结果

门店结论按样本构成阅读，不解释为经营能力。成交稀疏按有销售天数判定。预测是未来约一周的常数日率外推。

## 各门店销售额构成

![各门店销售额构成](charts/revenue_by_store.png)

{markdown_table(
    ["门店", "交易数", "销量", "销售额", "平均单笔销售额", "最大一笔（占比）"],
    store_rows,
)}

## 各产品销售数量

![各产品销售数量](charts/units_by_product.png)

## 样本期内成交稀疏

{markdown_table(
    ["产品", "类别", "销量", "有销售天数", "零销天数", "单日贡献全部销量", "标记"],
    sparse_rows,
)}

## 未来约一周销售额外推

![未来约一周销售额外推](charts/forecast_7_day_revenue_by_product.png)

一步回测 MAE（训练期日均）：{mae:.2f} 件；全零对照 MAE：{mae_zero:.2f} 件。

{markdown_table(
    ["产品", "有销售天数", "零销天数", "单日贡献全部销量", "外推 7 日销量", "取整下单区间", "外推销售额"],
    forecast_rows,
)}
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
    detail, store_frame, sparse_sql, _n_before, _n_after = run_sql_pipeline(
        products, sales, stores
    )

    show_step(3, "使用 Pandas、列表和字典分析数据")
    product_summary, _product_quantity, store_kpis, sparse_movers, demand_profile = (
        analyze_with_pandas(products, detail, store_frame)
    )
    sql_sparse_ids = set(sparse_sql["product_id"])
    pandas_sparse_ids = set(
        demand_profile.loc[
            demand_profile["days_with_sales"] <= SPARSE_SALES_DAY_MAX, "product_id"
        ]
    )
    if sql_sparse_ids != pandas_sparse_ids:
        raise AssertionError("SQL LEFT JOIN 与 Pandas 成交稀疏名单不一致")
    print("SQL 与 Pandas 成交稀疏名单一致：", sorted(int(i) for i in pandas_sparse_ids))

    show_step(4, "生成描述性分析图表")
    charts = create_analysis_charts(detail, product_summary, store_kpis, sparse_movers)
    for chart in charts:
        print(f"已生成：{chart}")

    show_step(5, "建立未来约一周的常数日率外推")
    forecast, baseline, mae, mae_zero = build_sales_forecast(
        products, sales, demand_profile
    )
    forecast_chart = summarize_and_chart_forecast(
        forecast, baseline, mae, mae_zero, sparse_movers
    )
    print(f"已生成：{forecast_chart}")

    preview = write_results_preview(
        store_kpis, sparse_movers, baseline, mae, mae_zero
    )
    print(f"结果预览页面：{preview}")

    show_step(6, "演示完成")
    print("本次演示已完成数据验证、SQL、Pandas、列表/字典、图表和日率外推。")
    print(f"预测图片保存位置：{forecast_chart.resolve()}")
    print(f"请打开结果预览页面：{preview.resolve()}")
    print("重要说明：4 天样本只能展示方法；日率外推不能用于补货或复制门店经验。")


if __name__ == "__main__":
    main()
