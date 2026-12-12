"""Polyglot ETL: MySQL + MongoDB + CSV -> PostgreSQL stage and star schema.

Incremental strategy: re-read modest synthetic source snapshots, fingerprint the FULL
joined source row, upsert warehouse facts ONLY when a source-content SHA-256 changes.
This also picks up MongoDB ticket changes / external CSV revisions, not just MySQL timestamps.
"""
from __future__ import annotations
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
import pandas as pd
from pymongo import MongoClient
import mysql.connector
import psycopg2
from psycopg2.extras import execute_values, Json
from .config import Config, ROOT

VALID_STATUSES={'DELIVERED','IN_TRANSIT','CUSTOMS_HOLD','DELAYED'}


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value,sort_keys=True,default=str,ensure_ascii=False).encode('utf-8')).hexdigest()


def normalize_month(value) -> str:
    return pd.Timestamp(value).strftime('%Y-%m-01')


def validate_shipment(s:dict) -> list[tuple[str,str]]:
    """Explicit record-level data-quality rules; return (rule, reason) tuples."""
    errors=[]
    for field in ('shipment_id','shipment_code','customer_id','carrier_id','route_id','vessel_id','ship_date','eta_date'):
        if s.get(field) is None or str(s.get(field)).strip()=='':
            errors.append(('REQUIRED_FIELD',f'Missing {field}'))
    if float(s.get('weight_kg') or 0)<=0: errors.append(('POSITIVE_WEIGHT','Weight must exceed zero'))
    if (s.get('declared_value_usd') is None or float(s['declared_value_usd']) < 0): errors.append(('NONNEGATIVE_VALUE','Negative declared value'))
    if s.get('status') not in VALID_STATUSES: errors.append(('VALID_STATUS','Unknown status'))
    if s.get('ship_date') and s.get('eta_date') and s['eta_date']<s['ship_date']:
        errors.append(('DATE_ORDER','ETA before ship date'))
    if s.get('delivered_date') and s.get('ship_date') and s['delivered_date']<s['ship_date']:
        errors.append(('DATE_ORDER','Delivered before ship date'))
    return errors


def extract_mysql(cfg:Config):
    tables=['customer','carrier','port','vessel','route','shipment','freight_charge','customs_clearance']
    conn=mysql.connector.connect(**cfg.mysql_kwargs())
    try:
        cursor=conn.cursor(dictionary=True)
        out={}
        for table in tables:
            cursor.execute('SELECT * FROM `'+table+'`')  # fixed allowlisted names, never user-provided
            out[table]=cursor.fetchall()
        cursor.close()
        return out
    finally:conn.close()


def extract_mongo(cfg:Config):
    client=MongoClient(cfg.mongo_uri,serverSelectionTimeoutMS=9000)
    try:
        db=client[cfg.mongo_database]
        result={}
        for name in ['tracking_events','service_tickets']:
            result[name]={r['_id']:r['n'] for r in db[name].aggregate([
                {'$group':{'_id':'$shipment_code','n':{'$sum':1}}}])}
        result['counts']={name:db[name].count_documents({})
                          for name in ['tracking_events','service_tickets','customs_documents']}
        return result
    finally:client.close()


def extract_external(base=ROOT/'data/external'):
    congestion=pd.read_csv(Path(base)/'port_congestion.csv')
    fuel=pd.read_csv(Path(base)/'regional_fuel_prices.csv')
    for df in (congestion,fuel):
        df['month']=pd.to_datetime(df['month']).dt.strftime('%Y-%m-01')
    return congestion,fuel


def _batch(cur,sql,rows,page=500):
    if rows: execute_values(cur,sql,rows,page_size=page)


def _log_issues(cur,run_id,issues):
    rows=[(run_id,*issue) for issue in issues]
    _batch(cur,'''INSERT INTO etl_audit.dq_issue
                  (run_id,source_name,record_key,rule_name,severity,explanation) VALUES %s''',rows)


def make_integrated_rows(raw, mongo, congestion, fuel):
    """Pure transformation and source reconciliation, easily tested without databases."""
    ports={r['port_id']:r for r in raw['port']}
    routes={r['route_id']:r for r in raw['route']}
    charges=defaultdict(float);base_charge=defaultdict(float)
    for c in raw['freight_charge']:
        amount=float(c['amount_usd'])
        charges[c['shipment_id']]+=amount
        if c['charge_type']=='BASE_FREIGHT':base_charge[c['shipment_id']]+=amount
    customs={r['shipment_id']:r for r in raw['customs_clearance']}
    cong_index={(r.port_code,r.month):r for r in congestion.itertuples(index=False)}
    fuel_index={(r.region,r.month):r for r in fuel.itertuples(index=False)}
    issues=[];accepted=[];seen=set()
    for ship in raw['shipment']:
        code=ship.get('shipment_code') or '<MISSING>'
        if code in seen:
            issues.append(('MySQL',code,'DUPLICATE_SHIPMENT','ERROR','Duplicate shipment code'))
            continue
        seen.add(code)
        errors=validate_shipment(ship)
        if ship.get('route_id') not in routes:
            errors.append(('VALID_ROUTE','Missing referenced route'))
        if errors:
            for rule,msg in errors:issues.append(('MySQL',code,rule,'ERROR',msg))
            continue
        route=routes[ship['route_id']]
        port=ports.get(route['origin_port_id'])
        if port is None:
            issues.append(('MySQL',code,'VALID_PORT','ERROR','Missing route origin port'))
            continue
        month=normalize_month(ship['ship_date'])
        c=cong_index.get((port['port_code'],month))
        f=fuel_index.get((port['region'],month))
        if c is None:issues.append(('CSV',code,'MISSING_CONGESTION','WARNING',f'No port congestion for {month}'))
        if f is None:issues.append(('CSV',code,'MISSING_FUEL_PRICE','WARNING',f'No fuel price for {month}'))
        actual=ship.get('delivered_date')
        delay=max(0,(actual-ship['eta_date']).days) if actual else None
        clean={
            'shipment_id':ship['shipment_id'],'shipment_code':code,
            'customer_id':ship['customer_id'],'carrier_id':ship['carrier_id'],
            'route_id':ship['route_id'],'vessel_id':ship['vessel_id'],
            'ship_date':ship['ship_date'],'eta_date':ship['eta_date'],
            'delivered_date':actual,'status':ship['status'],
            'cargo_category':ship['cargo_category'],'weight_kg':float(ship['weight_kg']),
            'declared_value_usd':float(ship['declared_value_usd']),
            'base_freight_usd':round(base_charge[ship['shipment_id']],2),
            'total_charges_usd':round(charges[ship['shipment_id']],2),
            'delay_days':delay,'is_delayed':None if delay is None else delay>0,
            'customs_held_days':int(customs.get(ship['shipment_id'],{}).get('held_days',0)),
            'customs_status':customs.get(ship['shipment_id'],{}).get('clearance_status','UNKNOWN'),
            'tracking_event_count':mongo['tracking_events'].get(code,0),
            'ticket_count':mongo['service_tickets'].get(code,0),
            'origin_congestion_index':None if c is None else float(c.congestion_index),
            'origin_wait_hours':None if c is None else float(c.avg_wait_hours),
            'bunker_fuel_usd_per_ton':None if f is None else float(f.bunker_fuel_usd_per_ton),
            'last_updated':ship['last_updated']}
        if clean['total_charges_usd']<0:
            issues.append(('MySQL',code,'NONNEGATIVE_CHARGES','ERROR','Freight charges below zero'))
            continue
        clean['source_hash']=fingerprint(clean)
        accepted.append(clean)
    # CSV-level duplicate check and missing-field check (additional documented rules)
    for name,df,key_cols in [('port_congestion',congestion,['port_code','month']),
                              ('regional_fuel_prices',fuel,['region','month'])]:
        duplicate=int(df.duplicated(subset=key_cols).sum())
        if duplicate:issues.append(('CSV',name,'DUPLICATE_EXTERNAL_KEY','WARNING',f'{duplicate} duplicate keys'))
        missing=int(df[key_cols].isna().any(axis=1).sum())
        if missing:issues.append(('CSV',name,'REQUIRED_EXTERNAL_KEY','ERROR',f'{missing} rows missing keys'))
    return accepted,issues


def _dimension_upserts(cur,raw):
    specs=[
        ('customer','dim_customer',['customer_id','customer_name','segment','country']),
        ('carrier','dim_carrier',['carrier_id','carrier_name','home_region','service_tier']),
        ('port','dim_port',['port_id','port_code','port_name','country','region']),
        ('vessel','dim_vessel',['vessel_id','vessel_name','capacity_teu','carrier_id']),
    ]
    for source,target,cols in specs:
        rows=[tuple(r[c] for c in cols) for r in raw[source]]
        updates=','.join(f'{c}=EXCLUDED.{c}' for c in cols[1:])
        _batch(cur,f"INSERT INTO dw.{target} ({','.join(cols)}) VALUES %s ON CONFLICT ({cols[0]}) DO UPDATE SET {updates}",rows)
    cur.execute('SELECT port_id,port_key FROM dw.dim_port')
    port_keys=dict(cur.fetchall())
    rows=[(r['route_id'],port_keys[r['origin_port_id']],port_keys[r['destination_port_id']],
           r['distance_nm'],r['planned_transit_days']) for r in raw['route']]
    _batch(cur,'''INSERT INTO dw.dim_route
       (route_id,origin_port_key,destination_port_key,distance_nm,planned_transit_days)
       VALUES %s ON CONFLICT(route_id) DO UPDATE SET
       origin_port_key=EXCLUDED.origin_port_key,
       destination_port_key=EXCLUDED.destination_port_key,
       distance_nm=EXCLUDED.distance_nm,
       planned_transit_days=EXCLUDED.planned_transit_days''',rows)


def _date_rows(records):
    dates=set()
    for row in records:
        for field in ('ship_date','eta_date','delivered_date'):
            if row[field] is not None:dates.add(row[field])
    result=[]
    for dt in sorted(dates):
        result.append((int(dt.strftime('%Y%m%d')),dt,dt.year,(dt.month-1)//3+1,
                       dt.month,dt.day,dt.strftime('%Y-%m')))
    return result


def _warehouse_load(cur,records,raw,mongo,congestion,fuel):
    _dimension_upserts(cur,raw)
    _batch(cur,'''INSERT INTO dw.dim_date
       (date_key,calendar_date,year,quarter,month,day_of_month,month_label)
       VALUES %s ON CONFLICT(date_key) DO NOTHING''',_date_rows(records))
    lookup={}
    for entity in ['customer','carrier','route','vessel']:
        cur.execute(f'SELECT {entity}_id,{entity}_key FROM dw.dim_{entity}')
        lookup[entity]=dict(cur.fetchall())
    stage=[]
    for row in records:
        ship_id=row['shipment_id']
        stage.append((ship_id,row['shipment_code'],Json(row,dumps=lambda x:json.dumps(x,default=str)),
                      row['source_hash'],row['last_updated']))
    _batch(cur,'''INSERT INTO stg.shipment_snapshot
      (shipment_id,source_key,payload,source_hash,source_updated_at) VALUES %s
      ON CONFLICT(shipment_id) DO UPDATE SET source_key=EXCLUDED.source_key,
      payload=EXCLUDED.payload,source_hash=EXCLUDED.source_hash,
      source_updated_at=EXCLUDED.source_updated_at,extracted_at=now()
      WHERE stg.shipment_snapshot.source_hash IS DISTINCT FROM EXCLUDED.source_hash''',stage)
    _batch(cur,'''INSERT INTO stg.mongo_metrics_snapshot (shipment_code,payload) VALUES %s
          ON CONFLICT(shipment_code) DO UPDATE SET payload=EXCLUDED.payload,extracted_at=now()
          WHERE stg.mongo_metrics_snapshot.payload IS DISTINCT FROM EXCLUDED.payload''',
           [(r['shipment_code'],Json({'events':r['tracking_event_count'],'tickets':r['ticket_count']})) for r in records])
    _batch(cur,'''INSERT INTO stg.port_congestion_snapshot (port_code,month,payload) VALUES %s
       ON CONFLICT(port_code,month) DO UPDATE SET payload=EXCLUDED.payload''',
        [(r.port_code,r.month,Json({'congestion_index':float(r.congestion_index),
                                    'avg_wait_hours':float(r.avg_wait_hours)}))
         for r in congestion.itertuples(index=False)])
    _batch(cur,'''INSERT INTO stg.fuel_price_snapshot(region,month,payload) VALUES %s
       ON CONFLICT(region,month) DO UPDATE SET payload=EXCLUDED.payload''',
       [(r.region,r.month,Json({'bunker_fuel_usd_per_ton':float(r.bunker_fuel_usd_per_ton)}))
        for r in fuel.itertuples(index=False)])
    cur.execute('SELECT shipment_id,source_hash FROM dw.fact_shipment')
    existing=dict(cur.fetchall())
    changed=[r for r in records if existing.get(r['shipment_id']) != r['source_hash']]
    columns=['shipment_id','shipment_code','customer_key','carrier_key','route_key','vessel_key',
             'ship_date_key','eta_date_key','arrival_date_key','status','cargo_category','weight_kg',
             'declared_value_usd','base_freight_usd','total_charges_usd','delay_days','is_delayed',
             'customs_held_days','customs_status','tracking_event_count','ticket_count',
             'origin_congestion_index','origin_wait_hours','bunker_fuel_usd_per_ton',
             'source_hash','source_last_updated']
    def dt_key(dt):return int(dt.strftime('%Y%m%d')) if dt else None
    rows=[]
    for r in changed:
        rows.append((r['shipment_id'],r['shipment_code'],lookup['customer'][r['customer_id']],
          lookup['carrier'][r['carrier_id']],lookup['route'][r['route_id']],lookup['vessel'][r['vessel_id']],
          dt_key(r['ship_date']),dt_key(r['eta_date']),dt_key(r['delivered_date']),r['status'],
          r['cargo_category'],r['weight_kg'],r['declared_value_usd'],r['base_freight_usd'],
          r['total_charges_usd'],r['delay_days'],r['is_delayed'],r['customs_held_days'],
          r['customs_status'],r['tracking_event_count'],r['ticket_count'],r['origin_congestion_index'],
          r['origin_wait_hours'],r['bunker_fuel_usd_per_ton'],r['source_hash'],r['last_updated']))
    update=','.join(f'{x}=EXCLUDED.{x}' for x in columns[1:])
    _batch(cur,f'''INSERT INTO dw.fact_shipment ({','.join(columns)}) VALUES %s
       ON CONFLICT(shipment_id) DO UPDATE SET {update},warehouse_updated_at=now()
       WHERE dw.fact_shipment.source_hash IS DISTINCT FROM EXCLUDED.source_hash''',rows)
    cur.execute('REFRESH MATERIALIZED VIEW dw.mv_carrier_scorecard')
    return {'source_valid_records':len(records),'new_or_changed_fact_rows':len(changed),
            'unchanged_fact_rows':len(records)-len(changed),
            'total_fact_rows_after_load':len(existing)+sum(1 for r in changed if r['shipment_id'] not in existing)}


def run_etl(cfg=None):
    cfg=cfg or Config()
    conn=psycopg2.connect(cfg.pg_dsn)
    run_id=None
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO etl_audit.etl_run(status) VALUES('RUNNING') RETURNING run_id")
                run_id=cur.fetchone()[0]
        raw=extract_mysql(cfg)
        mongo=extract_mongo(cfg)
        congestion,fuel=extract_external()
        records,issues=make_integrated_rows(raw,mongo,congestion,fuel)
        if not records:raise RuntimeError('Zero validated shipments: ETL refused to erase/rebuild warehouse')
        counts={'mysql_tables':{name:len(rows) for name,rows in raw.items()},
                'mongo_collections':mongo['counts'],
                'external_port_congestion':len(congestion),'external_fuel_prices':len(fuel)}
        with conn:
            with conn.cursor() as cur:
                loaded=_warehouse_load(cur,records,raw,mongo,congestion,fuel)
                _log_issues(cur,run_id,issues)
                result={'run_id':run_id,'status':'SUCCESS','source_counts':counts,
                        'quality_issues':len(issues),'etl_metrics':loaded}
                cur.execute('''UPDATE etl_audit.etl_run SET status='SUCCESS',finished_at=now(),
                              source_counts=%s,metrics=%s WHERE run_id=%s''',
                            (Json(counts),Json({**loaded,'data_quality_issues':len(issues)}),run_id))
        _write_run_log(result,cfg)
        print(json.dumps(result,indent=2))
        return result
    except Exception as exc:
        conn.rollback()
        if run_id:
            with conn:
                with conn.cursor() as cur:
                    cur.execute("UPDATE etl_audit.etl_run SET status='FAILED',finished_at=now(),error_message=%s WHERE run_id=%s",
                                (str(exc)[:1800],run_id))
        _write_run_log({'run_id':run_id,'status':'FAILED','error_type':type(exc).__name__},cfg)
        raise
    finally:conn.close()


def _write_run_log(payload,cfg):
    target=ROOT/cfg.log_dir
    target.mkdir(parents=True,exist_ok=True)
    with (target/'etl_runs.jsonl').open('a',encoding='utf-8') as f:
        f.write(json.dumps(payload,default=str)+'\n')
