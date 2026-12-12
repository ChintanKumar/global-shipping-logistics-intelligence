"""Real integration acceptance tests (must run on YOUR Mac with all four services)."""
import json
from pathlib import Path
import mysql.connector
from pymongo import MongoClient
import psycopg2
from src.config import Config,ROOT
from src.ai import validate_select_sql,UnsafeSQL, retrieve_documents


def verify():
    cfg=Config();checks=[]
    def check(name,ok,detail):
        checks.append({'test':name,'pass':bool(ok),'detail':str(detail)})
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    m=mysql.connector.connect(**cfg.mysql_kwargs())
    try:
        c=m.cursor();c.execute('SELECT COUNT(*) FROM shipment');my_count=c.fetchone()[0]
        c.execute('SHOW PROCEDURE STATUS WHERE Db=%s',(cfg.mysql_database,));proc=c.fetchall()
        c.execute('SHOW FUNCTION STATUS WHERE Db=%s',(cfg.mysql_database,));func=c.fetchall()
        c.execute("SHOW TRIGGERS LIKE 'shipment'");trigs=c.fetchall()
        check('MySQL 5,000+ records',my_count>=5000,my_count)
        check('MySQL 2 procedures',len(proc)>=2,len(proc))
        check('MySQL 2 functions',len(func)>=2,len(func))
        # Other trigger is on freight/related tables; inspect information_schema
        c.execute('SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema=%s',(cfg.mysql_database,))
        nt=c.fetchone()[0]
        check('MySQL 2 triggers',nt>=2,nt)
    finally:m.close()
    mongo=MongoClient(cfg.mongo_uri)
    try:
        db=mongo[cfg.mongo_database];cols=db.list_collection_names()
        numbers={x:db[x].count_documents({}) for x in ('tracking_events','service_tickets','customs_documents')}
        check('MongoDB 3 collections',all(x in cols for x in numbers),cols)
        check('MongoDB 1,000+ documents',sum(numbers.values())>=1000,numbers)
    finally:mongo.close()
    pg=psycopg2.connect(cfg.pg_dsn)
    try:
        cur=pg.cursor()
        cur.execute('SELECT COUNT(*) FROM dw.fact_shipment');fact_count=cur.fetchone()[0]
        check('Warehouse shipment count matches MySQL',my_count==fact_count,(my_count,fact_count))
        cur.execute('SELECT COUNT(*) FROM etl_audit.etl_run WHERE status=\'SUCCESS\'');runs=cur.fetchone()[0]
        check('Successful ETL run exists',runs>0,runs)
        cur.execute('SELECT COUNT(*) FROM dw.fact_shipment WHERE origin_congestion_index IS NOT NULL AND bunker_fuel_usd_per_ton IS NOT NULL')
        joined=cur.fetchone()[0]
        check('Both external sources joined',joined>=int(my_count*.95),(joined,my_count))
        cur.execute('SELECT COUNT(*) FROM dw.fact_shipment WHERE tracking_event_count>0');events=cur.fetchone()[0]
        check('MongoDB events integrated into warehouse',events>0,events)
        cur.execute('SELECT COUNT(*) FROM rag.document_chunks');rag_count=cur.fetchone()[0]
        check('RAG chunks indexed',rag_count>0,rag_count)
        cur.execute("SELECT COUNT(*) FROM pg_indexes WHERE schemaname='dw' AND indexname='idx_fact_carrier'")
        check('Warehouse indexes created',cur.fetchone()[0]==1,'idx_fact_carrier')
        cur.close()
    finally:pg.close()
    try:
        validate_select_sql('DELETE FROM dw.fact_shipment')
        check('Unsafe SQL blocked',False,'DELETE incorrectly allowed')
    except UnsafeSQL:
        check('Unsafe SQL blocked',True,'DELETE rejected')
    if cfg.pg_readonly_dsn:
        try:
            from src.ai import run_readonly_query
            actual=run_readonly_query('SELECT COUNT(*) AS total FROM dw.fact_shipment',row_limit=2)
            check('Read-only NL-to-SQL execution',actual['status']=='EXECUTED',actual['rows'])
        except Exception as exc:check('Read-only NL-to-SQL execution',False,type(exc).__name__)
    passed=sum(x['pass'] for x in checks)
    result={'score':f'{passed}/{len(checks)}','checks':checks}
    target=ROOT/'reports/live_tests_actual.json';target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(result,indent=2))
    print('\nLIVE INTEGRATION SCORE:',result['score'])
    return 0 if passed==len(checks) else 1


if __name__=='__main__':raise SystemExit(verify())
