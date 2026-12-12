# Data dictionary and mapping

## MySQL `shipping_ops`

| Table | Grain / primary key | Purpose |
|---|---|---|
| `customer` | `customer_id` | Customer segment and country |
| `carrier` | `carrier_id` | Operator name, service tier, region |
| `port` | `port_id`, unique `port_code` | Port country and trade region |
| `vessel` | `vessel_id`, unique `imo_number` | Synthetic vessel specifications and carrier |
| `route` | `route_id` | Origin/destination FKs, planned transit, distance |
| `shipment` | `shipment_id`, unique `shipment_code` | Booking status, departure, ETA, delivered date, cargo weight, declared value |
| `container` | `container_id`, unique `container_code` | Container assigned to shipment |
| `freight_charge` | `charge_id` | Freight/surcharge cost rows summed to shipment grain |
| `customs_clearance` | `clearance_id`, unique `shipment_id` | Compliance status, inspection and hold days |
| `tracking_event` | `tracking_id` | Relational shipment-event history |
| `shipment_audit` | `audit_id` | Trigger-generated status changes |

Two stored procedures: `sp_shipment_summary`, `sp_update_shipment_status`. Two functions: `fn_total_freight`, `fn_delay_days`. Two triggers: `trg_validate_shipment_before_insert`, `trg_audit_shipment_status`.

## MongoDB `shipping_events`

`tracking_events` (nested location and telemetry, array tags); `service_tickets` (nested details and tags); `customs_documents` (nested classification and checklist). All use the same `shipment_code` as MySQL `shipment`.

## CSV external sources

- `port_congestion.csv`: unique (`port_code`,`month`); numeric `congestion_index`, `avg_wait_hours`; categorical weather risk.
- `regional_fuel_prices.csv`: unique (`region`,`month`); numeric `bunker_fuel_usd_per_ton` and exchange reference.

The two sources use synthetic monthly measures; they do not claim to be actual freight markets, and the bunker reference price is not a shipment invoice rate.

## PostgreSQL `shipping_dw`

`dw.fact_shipment` is one fact row per MySQL shipment, not one row per charge or event. Dimensions: `dim_customer`, `dim_carrier`, `dim_port`, `dim_vessel`, `dim_route`, `dim_date`. Surrogate keys keep stable warehouse joins. Source fields are reconciled as follows:

| Fact column | Source field / transformation |
|---|---|
| `shipment_id`, `shipment_code` | MySQL shipment natural keys |
| `customer_key`, `carrier_key`, `route_key`, `vessel_key` | MySQL IDs resolved through warehouse dimensions |
| `total_charges_usd` | SUM of MySQL freight_charge.amount_usd by shipment |
| `customs_held_days` | MySQL customs_clearance.held_days |
| `tracking_event_count` | MongoDB `tracking_events` aggregation grouped by shipment_code |
| `ticket_count` | MongoDB `service_tickets` aggregation grouped by shipment_code |
| `origin_congestion_index`, `origin_wait_hours` | `port_congestion.csv` by origin port_code + shipping YYYY-MM |
| `bunker_fuel_usd_per_ton` | `regional_fuel_prices.csv` by origin region + shipping YYYY-MM |
| `delay_days`, `is_delayed` | Actual delivery date versus ETA; NULL for undelivered |
| `source_hash` | SHA-256 of normalized, integrated source values, enabling idempotent incremental upserts |
| `source_last_updated` | MySQL shipment last_updated |

`stg.shipment_snapshot` and other `stg` tables retain source lineage; `etl_audit.etl_run` and `etl_audit.dq_issue` preserve execution and quality evidence; `rag.document_chunks` stores local 768-dimensional semantic embeddings with source IDs.
