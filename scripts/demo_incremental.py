"""Controlled incremental load proof: change status, ETL one row, then restore."""
import json
import mysql.connector
from src.config import Config
from src.etl import run_etl


def demonstrate():
    cfg=Config()
    conn=mysql.connector.connect(**cfg.mysql_kwargs())
    cur=conn.cursor()
    try:
        cur.execute('SELECT status FROM shipment WHERE shipment_id=1')
        original=cur.fetchone()[0]
        replacement='DELAYED' if original!='DELAYED' else 'IN_TRANSIT'
        print(f'Original status={original}; demo status={replacement}')
        cur.callproc('sp_update_shipment_status',[1,replacement])
        conn.commit()
        first=run_etl(cfg)
        print('Changed-run metrics:',json.dumps(first['etl_metrics']))
        assert first['etl_metrics']['new_or_changed_fact_rows']>=1
    finally:
        try:
            cur.callproc('sp_update_shipment_status',[1,original]);conn.commit()
        finally:
            cur.close();conn.close()
    restored=run_etl(cfg)
    print('Restore-run metrics:',json.dumps(restored['etl_metrics']))
    print('Note: This demo affects one synthetic shipment and restores its status.')


if __name__=='__main__':demonstrate()
