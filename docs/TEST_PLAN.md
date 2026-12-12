# Capstone testing plan and acceptance evidence

Use `python -m pytest -q` for reproducible offline tests and `python -m scripts.verify_live` for real database integration. Save actual terminal outputs to `reports/` for demonstration. Do not fabricate pass results.

| ID | Area | Procedure | Expected outcome |
|---|---|---|---|
| T01 | MySQL volume | Count rows in shipping_ops.shipment | 5,500 seeded shipments |
| T02 | MySQL relationships | Query PK/FK constraints and join examples | Joined carrier/port/customer records |
| T03 | MySQL procedural SQL | SHOW PROCEDURES/FUNCTIONS/TRIGGERS; demo in transaction | At least two of each and status auditing |
| T04 | MongoDB document structure | Show sample nested event and arrays | 3 collections, >1,000 docs |
| T05 | MongoDB CRUD | `python -m scripts.mongo_crud_demo` | Create, read, update, delete with no leftover test record |
| T06 | External CSV | Count both files, inspect port/region/month keys | Both nonempty, unique business keys |
| T07 | Data quality | Unit test required fields, positive weight, nonnegative value, valid status, date order, duplicate keys and missing lookups | Invalid rows flagged or rejected |
| T08 | Warehouse counts | MySQL shipment count vs PostgreSQL fact | Equal for clean seeded data |
| T09 | Multi-source lineage | Inspect fact fields `ticket_count`,`tracking_event_count`,`origin_congestion_index`,`bunker_fuel_usd_per_ton` | Fields populated from Mongo and CSVs |
| T10 | Incremental load | Execute `python -m scripts.run_etl` twice without changes | First run inserts, second run 0 changed fact rows |
| T11 | Changed record | Update one MySQL shipment status and rerun ETL | 1 changed fact, source status audit trigger |
| T12 | PostgreSQL SQL | Run `sql/04_business_queries.sql` | 10 business queries + EXPLAIN execute; inspect outputs |
| T13 | Analytics and ML | `python -m scripts.run_analytics` | KPI JSON, three HTML charts, two evaluated model summaries |
| T14 | NL-to-SQL safety | Attempt DELETE, DROP, UPDATE, `pg_sleep`, unauthorized schema, multi-statements | Reject before DB; real reader is SELECT-only |
| T15 | NL-to-SQL correctness | Ask for low on-time carrier, inspect SQL/results | Approved SQL, result rows, grounded explanation |
| T16 | RAG | Ask customs escalation, verify retrieved passage citation | Supporting policy/document source references |
| T17 | Unsupported query | Ask about nonexistent customs rule | Refuse or clearly say evidence is inadequate |
| T18 | Dashboard | Use all Streamlit views | Live warehouse figures; errors and empty data handled |
| T19 | Security | Confirm .env excluded, readonly role, query logs | No passwords in source or prompts |

## Data quality rules

1. Required source ID and business-key presence (reject).
2. Positive shipment weight (reject).
3. Nonnegative declared value and consolidated freight (reject).
4. Allowed status codes only (reject).
5. ETA/delivered dates cannot precede ship date (reject).
6. Duplicate shipment codes (deduplicate by business key and log).
7. Referenced route and port must exist (reject).
8. Missing monthly port congestion/fuel join (log warning).
9. Duplicate external composite keys or missing CSV business keys (log).
10. Cross-source shipment IDs are reconciled through the same business key.

## Results template (fill with actual execution evidence)

- MySQL total rows: **PENDING LIVE CHECK**
- MongoDB collection counts: **PENDING LIVE CHECK**
- PostgreSQL fact count: **PENDING LIVE CHECK**
- Incremental repeat run changed rows: **PENDING LIVE CHECK**
- SQL safety rejection count: **PENDING LIVE CHECK**
- ML classification F1 / AUC: **PENDING LIVE CHECK**
- ML regression MAE / R²: **PENDING LIVE CHECK**
- Document RAG question and source excerpts: **PENDING LIVE CHECK**
- Live demo screenshots: **PENDING LIVE CAPTURE**

## Limitations

Synthetic records do not support external validity, ML predictive performance is not a real-world guarantee, a random train/test split is weaker than a time-based production backtest, and retrieval citations are evidence labels but require manual relevance review. Database/LLM safety requires a real read-only account, not prompt instructions alone.
