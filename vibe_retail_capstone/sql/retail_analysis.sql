-- Vibe Retail Capstone: SQL extraction and KPI queries (SQLite)

-- name: sales_detail
-- Join all three relational tables and calculate line-level estimated profit.
SELECT
    s.sale_id,
    s.sale_date,
    s.product_id,
    p.product_name,
    p.category,
    s.store_id,
    st.store_location,
    s.quantity,
    p.cost_price,
    p.retail_price,
    s.total_amount,
    ROUND(s.total_amount - (p.cost_price * s.quantity), 2) AS estimated_profit
FROM sales AS s
JOIN products AS p
    ON s.product_id = p.product_id
JOIN stores AS st
    ON s.store_id = st.store_id
ORDER BY s.sale_date, s.sale_id;

-- name: store_kpis
-- Compare revenue, units, estimated profit and average transaction value by store.
SELECT
    st.store_id,
    st.store_location,
    st.monthly_rent,
    COUNT(s.sale_id) AS transaction_count,
    SUM(s.quantity) AS total_units,
    ROUND(SUM(s.total_amount), 2) AS total_revenue,
    ROUND(AVG(s.total_amount), 2) AS average_sale_value,
    ROUND(SUM(s.total_amount - (p.cost_price * s.quantity)), 2) AS estimated_profit
FROM sales AS s
JOIN products AS p
    ON s.product_id = p.product_id
JOIN stores AS st
    ON s.store_id = st.store_id
GROUP BY st.store_id, st.store_location, st.monthly_rent
ORDER BY total_revenue DESC;

-- name: category_kpis
-- Summarize commercial performance by product category.
SELECT
    p.category,
    SUM(s.quantity) AS total_units,
    ROUND(SUM(s.total_amount), 2) AS total_revenue,
    ROUND(SUM(s.total_amount - (p.cost_price * s.quantity)), 2) AS estimated_profit,
    ROUND(
        100.0 * SUM(s.total_amount - (p.cost_price * s.quantity))
        / NULLIF(SUM(s.total_amount), 0),
        2
    ) AS estimated_margin_pct
FROM sales AS s
JOIN products AS p
    ON s.product_id = p.product_id
GROUP BY p.category
ORDER BY total_revenue DESC;

-- name: slow_movers
-- Products selling fewer than 3 units are flagged as potential overstock risks.
SELECT
    p.product_id,
    p.product_name,
    p.category,
    COALESCE(SUM(s.quantity), 0) AS total_units,
    ROUND(COALESCE(SUM(s.total_amount), 0), 2) AS total_revenue
FROM products AS p
LEFT JOIN sales AS s
    ON p.product_id = s.product_id
GROUP BY p.product_id, p.product_name, p.category
HAVING COALESCE(SUM(s.quantity), 0) < 3
ORDER BY total_units, p.product_name;

-- name: store_aov_with_minimum_sample
-- HAVING removes stores with fewer than two observed transactions.
SELECT
    st.store_location,
    COUNT(s.sale_id) AS transaction_count,
    ROUND(AVG(s.total_amount), 2) AS average_sale_value
FROM sales AS s
JOIN stores AS st
    ON s.store_id = st.store_id
GROUP BY st.store_id, st.store_location
HAVING COUNT(s.sale_id) >= 2
ORDER BY average_sale_value DESC;
