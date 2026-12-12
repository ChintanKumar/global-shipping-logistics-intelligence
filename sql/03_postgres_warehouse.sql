-- Global Shipping & Logistics warehouse. Safe to re-run (IF NOT EXISTS where possible).
-- Run inside database shipping_dw; do NOT run against your other course databases.
CREATE SCHEMA IF NOT EXISTS stg;
CREATE SCHEMA IF NOT EXISTS dw;
CREATE SCHEMA IF NOT EXISTS etl_audit;
CREATE SCHEMA IF NOT EXISTS rag;
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS etl_audit.etl_run (
 run_id BIGSERIAL PRIMARY KEY, started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 finished_at TIMESTAMPTZ, status VARCHAR(30) NOT NULL,
 source_counts JSONB NOT NULL DEFAULT '{}'::jsonb,
 metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
 error_message TEXT
);
CREATE TABLE IF NOT EXISTS etl_audit.dq_issue (
 issue_id BIGSERIAL PRIMARY KEY, run_id BIGINT REFERENCES etl_audit.etl_run(run_id),
 source_name VARCHAR(50) NOT NULL, record_key TEXT NOT NULL,
 rule_name VARCHAR(100) NOT NULL, severity VARCHAR(12) NOT NULL,
 explanation TEXT NOT NULL, recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS stg.shipment_snapshot (
 shipment_id INTEGER PRIMARY KEY, source_key VARCHAR(25) NOT NULL,
 payload JSONB NOT NULL, source_hash CHAR(64) NOT NULL,
 source_updated_at TIMESTAMP, extracted_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS stg.mongo_metrics_snapshot (
 shipment_code VARCHAR(25) PRIMARY KEY, payload JSONB NOT NULL,
 extracted_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS stg.port_congestion_snapshot (
 port_code VARCHAR(12), month DATE, payload JSONB,
 PRIMARY KEY(port_code,month)
);
CREATE TABLE IF NOT EXISTS stg.fuel_price_snapshot (
 region VARCHAR(40), month DATE, payload JSONB,
 PRIMARY KEY(region,month)
);

CREATE TABLE IF NOT EXISTS dw.dim_customer (
 customer_key BIGSERIAL PRIMARY KEY, customer_id INTEGER NOT NULL UNIQUE,
 customer_name VARCHAR(120) NOT NULL, segment VARCHAR(30), country VARCHAR(80)
);
CREATE TABLE IF NOT EXISTS dw.dim_carrier (
 carrier_key BIGSERIAL PRIMARY KEY, carrier_id INTEGER NOT NULL UNIQUE,
 carrier_name VARCHAR(120) NOT NULL, home_region VARCHAR(40), service_tier VARCHAR(30)
);
CREATE TABLE IF NOT EXISTS dw.dim_port (
 port_key BIGSERIAL PRIMARY KEY, port_id INTEGER NOT NULL UNIQUE,
 port_code VARCHAR(12) NOT NULL UNIQUE, port_name VARCHAR(90), country VARCHAR(80), region VARCHAR(40)
);
CREATE TABLE IF NOT EXISTS dw.dim_vessel (
 vessel_key BIGSERIAL PRIMARY KEY, vessel_id INTEGER NOT NULL UNIQUE,
 vessel_name VARCHAR(120), capacity_teu INTEGER, carrier_id INTEGER
);
CREATE TABLE IF NOT EXISTS dw.dim_route (
 route_key BIGSERIAL PRIMARY KEY, route_id INTEGER NOT NULL UNIQUE,
 origin_port_key BIGINT NOT NULL REFERENCES dw.dim_port(port_key),
 destination_port_key BIGINT NOT NULL REFERENCES dw.dim_port(port_key),
 distance_nm INTEGER NOT NULL, planned_transit_days INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS dw.dim_date (
 date_key INTEGER PRIMARY KEY, calendar_date DATE NOT NULL UNIQUE,
 year INTEGER NOT NULL, quarter INTEGER NOT NULL, month INTEGER NOT NULL,
 day_of_month INTEGER NOT NULL, month_label VARCHAR(10) NOT NULL
);
CREATE TABLE IF NOT EXISTS dw.fact_shipment (
 shipment_key BIGSERIAL PRIMARY KEY, shipment_id INTEGER NOT NULL UNIQUE,
 shipment_code VARCHAR(25) NOT NULL UNIQUE,
 customer_key BIGINT NOT NULL REFERENCES dw.dim_customer(customer_key),
 carrier_key BIGINT NOT NULL REFERENCES dw.dim_carrier(carrier_key),
 route_key BIGINT NOT NULL REFERENCES dw.dim_route(route_key),
 vessel_key BIGINT NOT NULL REFERENCES dw.dim_vessel(vessel_key),
 ship_date_key INTEGER NOT NULL REFERENCES dw.dim_date(date_key),
 eta_date_key INTEGER NOT NULL REFERENCES dw.dim_date(date_key),
 arrival_date_key INTEGER REFERENCES dw.dim_date(date_key),
 status VARCHAR(30) NOT NULL, cargo_category VARCHAR(60),
 weight_kg NUMERIC(12,2), declared_value_usd NUMERIC(14,2),
 base_freight_usd NUMERIC(14,2), total_charges_usd NUMERIC(14,2),
 delay_days INTEGER, is_delayed BOOLEAN,
 customs_held_days INTEGER, customs_status VARCHAR(30),
 tracking_event_count INTEGER, ticket_count INTEGER,
 origin_congestion_index NUMERIC(7,2), origin_wait_hours NUMERIC(8,2),
 bunker_fuel_usd_per_ton NUMERIC(10,2),
 source_hash CHAR(64) NOT NULL,
 source_last_updated TIMESTAMP,
 warehouse_updated_at TIMESTAMPTZ DEFAULT now(),
 CHECK(weight_kg > 0), CHECK(total_charges_usd >= 0)
);
CREATE INDEX IF NOT EXISTS idx_fact_shipdate ON dw.fact_shipment(ship_date_key);
CREATE INDEX IF NOT EXISTS idx_fact_carrier ON dw.fact_shipment(carrier_key);
CREATE INDEX IF NOT EXISTS idx_fact_route ON dw.fact_shipment(route_key);
CREATE INDEX IF NOT EXISTS idx_fact_delayed ON dw.fact_shipment(is_delayed);
CREATE INDEX IF NOT EXISTS idx_fact_status ON dw.fact_shipment(status);
CREATE INDEX IF NOT EXISTS idx_stg_sourcehash ON stg.shipment_snapshot(source_hash);

CREATE OR REPLACE VIEW dw.vw_monthly_shipping AS
SELECT d.year, d.month, d.month_label, COUNT(*) shipments,
 SUM(f.total_charges_usd) total_freight_usd,
 ROUND(AVG(f.total_charges_usd),2) average_freight_usd,
 ROUND(AVG(CASE WHEN f.status='DELIVERED' AND f.is_delayed=false THEN 1.0
                WHEN f.status='DELIVERED' THEN 0.0 END)::numeric,3) on_time_delivery_rate,
 ROUND(AVG(f.origin_wait_hours),2) avg_origin_wait_hours
FROM dw.fact_shipment f JOIN dw.dim_date d ON d.date_key=f.ship_date_key
GROUP BY d.year,d.month,d.month_label;

CREATE OR REPLACE VIEW dw.vw_route_performance AS
SELECT r.route_id,p1.port_name origin_port,p2.port_name destination_port,
 p1.region origin_region,p2.region destination_region,
 COUNT(*) shipment_count, ROUND(AVG(f.total_charges_usd),2) avg_cost_usd,
 ROUND(AVG(f.origin_congestion_index),2) avg_congestion_index,
 ROUND(AVG(f.delay_days),2) avg_delay_days,
 ROUND(AVG(CASE WHEN f.status='DELIVERED' AND NOT f.is_delayed THEN 1.0
           WHEN f.status='DELIVERED' THEN 0.0 END)::numeric,3) on_time_rate
FROM dw.fact_shipment f JOIN dw.dim_route r ON f.route_key=r.route_key
JOIN dw.dim_port p1 ON p1.port_key=r.origin_port_key
JOIN dw.dim_port p2 ON p2.port_key=r.destination_port_key
GROUP BY r.route_id,p1.port_name,p2.port_name,p1.region,p2.region;

DROP MATERIALIZED VIEW IF EXISTS dw.mv_carrier_scorecard;
CREATE MATERIALIZED VIEW dw.mv_carrier_scorecard AS
SELECT c.carrier_id,c.carrier_name,c.service_tier,COUNT(*) shipment_count,
 ROUND(AVG(f.total_charges_usd),2) avg_freight_usd,
 ROUND(AVG(f.delay_days),2) avg_delay_days,
 ROUND(AVG(CASE WHEN f.status='DELIVERED' AND NOT f.is_delayed THEN 1.0
           WHEN f.status='DELIVERED' THEN 0.0 END)::numeric,3) on_time_rate
FROM dw.fact_shipment f JOIN dw.dim_carrier c ON c.carrier_key=f.carrier_key
GROUP BY c.carrier_id,c.carrier_name,c.service_tier;
CREATE UNIQUE INDEX idx_mv_carrier ON dw.mv_carrier_scorecard(carrier_id);

CREATE TABLE IF NOT EXISTS rag.document_chunks (
 chunk_id BIGSERIAL PRIMARY KEY, source_system VARCHAR(40) NOT NULL,
 source_id VARCHAR(80) NOT NULL, chunk_index INTEGER NOT NULL,
 content TEXT NOT NULL, metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
 embedding VECTOR(768) NOT NULL,
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(source_system,source_id,chunk_index)
);
CREATE INDEX IF NOT EXISTS idx_rag_embedding_hnsw ON rag.document_chunks
USING hnsw(embedding vector_cosine_ops) WITH(m=16,ef_construction=64);
CREATE INDEX IF NOT EXISTS idx_rag_metadata ON rag.document_chunks USING gin(metadata);
