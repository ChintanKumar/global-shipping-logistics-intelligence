USE shipping_ops;
-- Q1 Multi-table joins + aggregation
SELECT cr.carrier_name,po.port_name origin,pd.port_name destination,
 COUNT(DISTINCT s.shipment_id) shipment_count,SUM(fc.amount_usd) total_freight
FROM shipment s JOIN carrier cr ON s.carrier_id=cr.carrier_id
JOIN route r ON s.route_id=r.route_id JOIN port po ON po.port_id=r.origin_port_id
JOIN port pd ON pd.port_id=r.destination_port_id
LEFT JOIN freight_charge fc ON fc.shipment_id=s.shipment_id
GROUP BY cr.carrier_name,po.port_name,pd.port_name ORDER BY total_freight DESC LIMIT 10;
-- Q2 Nested subquery: above-average freight shipment
SELECT shipment_code FROM shipment WHERE shipment_id IN
(SELECT shipment_id FROM freight_charge GROUP BY shipment_id
 HAVING SUM(amount_usd) > (SELECT AVG(amount_usd) FROM freight_charge));
-- Q3 Correlated subquery: shipments above own carrier's mean declared value
SELECT s.shipment_code,s.declared_value_usd FROM shipment s
WHERE s.declared_value_usd > (SELECT AVG(s2.declared_value_usd) FROM shipment s2
 WHERE s2.carrier_id=s.carrier_id) LIMIT 20;
-- Q4 UNION: at-risk operational statuses
SELECT shipment_code,'Customs' risk_type FROM shipment WHERE status='CUSTOMS_HOLD'
UNION ALL
SELECT shipment_code,'Delayed' risk_type FROM shipment WHERE status='DELAYED' LIMIT 20;
-- Q5 Aggregates + HAVING
SELECT cargo_category,COUNT(*) shipment_count,AVG(weight_kg) mean_weight
FROM shipment GROUP BY cargo_category HAVING COUNT(*)>30 ORDER BY shipment_count DESC;
-- Q6 View, procedures and functions (run manually)
SELECT * FROM vw_carrier_performance ORDER BY on_time_rate ASC LIMIT 10;
CALL sp_shipment_summary('SHP-000001');
SELECT fn_total_freight(1),fn_delay_days(1);
-- To demonstrate trigger, run in a transaction then ROLLBACK:
-- START TRANSACTION; CALL sp_update_shipment_status(1,'DELAYED');
-- SELECT * FROM shipment_audit WHERE shipment_id=1 ORDER BY audit_id DESC LIMIT 1;
-- ROLLBACK;
