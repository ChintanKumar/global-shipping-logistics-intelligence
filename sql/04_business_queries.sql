-- Ten business questions for the Global Shipping Logistics platform.
-- Run: psql -d shipping_dw -f sql/04_business_queries.sql
-- 1. Monthly volumes and average freight
SELECT * FROM dw.vw_monthly_shipping ORDER BY year, month;
-- 2. Carrier on-time shipment performance
SELECT * FROM dw.mv_carrier_scorecard ORDER BY on_time_rate NULLS LAST LIMIT 10;
-- 3. Routes with highest average observed delay
SELECT * FROM dw.vw_route_performance WHERE shipment_count >= 10 ORDER BY avg_delay_days DESC NULLS LAST LIMIT 10;
-- 4. Top customers by logistics spending
SELECT c.customer_name,COUNT(*) shipment_count,SUM(f.total_charges_usd) spend_usd
FROM dw.fact_shipment f JOIN dw.dim_customer c ON f.customer_key=c.customer_key
GROUP BY c.customer_name ORDER BY spend_usd DESC LIMIT 10;
-- 5. Average customs hold duration by origin region
SELECT p.region,ROUND(AVG(f.customs_held_days),2) avg_customs_hold_days
FROM dw.fact_shipment f JOIN dw.dim_route r ON f.route_key=r.route_key
JOIN dw.dim_port p ON r.origin_port_key=p.port_key GROUP BY p.region ORDER BY avg_customs_hold_days DESC;
-- 6. Average freight cost for different cargo categories
SELECT cargo_category,COUNT(*) shipments,ROUND(AVG(total_charges_usd),2) avg_cost_usd
FROM dw.fact_shipment GROUP BY cargo_category ORDER BY avg_cost_usd DESC;
-- 7. Relationship between congestion and late delivery
SELECT CASE WHEN origin_congestion_index >= 60 THEN 'High congestion' ELSE 'Lower congestion' END congestion_band,
COUNT(*) shipments,ROUND(AVG(CASE WHEN is_delayed THEN 1 ELSE 0 END),3) late_rate
FROM dw.fact_shipment WHERE status='DELIVERED' GROUP BY 1 ORDER BY 1;
-- 8. Month-on-month change in freight charges
SELECT year,month,total_freight_usd,
LAG(total_freight_usd) OVER (ORDER BY year,month) prior_month_freight,
ROUND(100*(total_freight_usd - LAG(total_freight_usd) OVER (ORDER BY year,month)) /
NULLIF(LAG(total_freight_usd) OVER (ORDER BY year,month),0),2) monthly_change_pct
FROM dw.vw_monthly_shipping ORDER BY year,month;
-- 9. Cargo categories most affected by customer complaints
SELECT cargo_category, SUM(ticket_count) tickets, COUNT(*) shipments,
ROUND(SUM(ticket_count)::numeric / NULLIF(COUNT(*),0),3) tickets_per_shipment
FROM dw.fact_shipment GROUP BY cargo_category ORDER BY tickets_per_shipment DESC;
-- 10. Most cost-intensive port corridors with frequent shipment volume
SELECT p1.port_name origin,p2.port_name destination,COUNT(*) shipments,
ROUND(AVG(f.total_charges_usd),2) avg_cost_usd
FROM dw.fact_shipment f JOIN dw.dim_route r ON f.route_key=r.route_key
JOIN dw.dim_port p1 ON p1.port_key=r.origin_port_key
JOIN dw.dim_port p2 ON p2.port_key=r.destination_port_key
GROUP BY p1.port_name,p2.port_name HAVING COUNT(*)>=15 ORDER BY avg_cost_usd DESC LIMIT 15;
-- Query-plan demo: compare before/after index choices (use actual EXPLAIN output in report)
EXPLAIN (ANALYZE, BUFFERS)
SELECT shipment_code,total_charges_usd FROM dw.fact_shipment WHERE carrier_key=1 ORDER BY total_charges_usd DESC LIMIT 30;
