"""Load deterministic synthetic records into MySQL; uses idempotent INSERT IGNORE."""
import argparse
from src.config import Config
from src.synthetic import make_relational

TABLES = [
    ('port','port_id,port_code,port_name,country,region'),
    ('customer','customer_id,customer_name,segment,country'),
    ('carrier','carrier_id,carrier_name,home_region,service_tier'),
    ('vessel','vessel_id,vessel_name,imo_number,capacity_teu,carrier_id'),
    ('route','route_id,origin_port_id,destination_port_id,distance_nm,planned_transit_days'),
    ('shipment','shipment_id,shipment_code,customer_id,carrier_id,vessel_id,route_id,cargo_category,weight_kg,declared_value_usd,ship_date,eta_date,delivered_date,status,last_updated'),
    ('container','container_id,container_code,shipment_id,container_type,gross_weight_kg'),
    ('freight_charge','charge_id,shipment_id,charge_type,amount_usd,invoice_date'),
    ('customs_clearance','clearance_id,shipment_id,clearance_status,inspection_flag,held_days,cleared_date'),
    ('tracking_event','tracking_id,shipment_id,port_id,event_type,event_time'),
]
KEYS=['ports','customers','carriers','vessels','routes','shipments','containers','freight_charges','customs_clearances','tracking_events']


def seed_mysql(reset=False, count=5500):
    import mysql.connector
    cfg=Config()
    data=make_relational(count=count)
    conn=mysql.connector.connect(**cfg.mysql_kwargs())
    try:
        cursor=conn.cursor()
        if reset:
            cursor.execute('SET FOREIGN_KEY_CHECKS=0')
            for table,_ in reversed(TABLES): cursor.execute(f'DELETE FROM `{table}`')
            cursor.execute('DELETE FROM shipment_audit')
            cursor.execute('SET FOREIGN_KEY_CHECKS=1')
            conn.commit()
        summary={}
        for (table,columns),key in zip(TABLES,KEYS):
            rows=data[key]
            marks=','.join(['%s']*len(rows[0]))
            statement=f'INSERT IGNORE INTO `{table}` ({columns}) VALUES ({marks})'
            for i in range(0,len(rows),800): cursor.executemany(statement,rows[i:i+800])
            summary[table]=len(rows)
            conn.commit()
        for table,_ in TABLES:
            cursor.execute(f'SELECT COUNT(*) FROM `{table}`')
            summary[table]=cursor.fetchone()[0]
        print('MySQL operational row counts:',summary)
        return summary
    finally: conn.close()


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--reset',action='store_true');ap.add_argument('--count',type=int,default=5500)
    opts=ap.parse_args();seed_mysql(opts.reset,opts.count)
