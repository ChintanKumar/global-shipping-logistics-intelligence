"""Provision least-privilege PostgreSQL role for Llama-generated SELECT queries."""
import os
import psycopg2
from psycopg2 import sql
from src.config import Config


def create_reader():
    cfg=Config()
    password=os.getenv('PG_READER_PASSWORD')
    if not password or password.startswith('choose-'):
        raise RuntimeError('Set a strong PG_READER_PASSWORD in your private .env before provisioning')
    connection=psycopg2.connect(cfg.pg_dsn)
    try:
        connection.autocommit=True
        with connection.cursor() as cur:
            cur.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',('shipping_reader',))
            if cur.fetchone():
                cur.execute(sql.SQL('ALTER ROLE {} PASSWORD {}').format(sql.Identifier('shipping_reader'),sql.Literal(password)))
            else:
                cur.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(sql.Identifier('shipping_reader'),sql.Literal(password)))
            cur.execute('GRANT CONNECT ON DATABASE shipping_dw TO shipping_reader')
            cur.execute('GRANT USAGE ON SCHEMA dw TO shipping_reader')
            cur.execute('GRANT SELECT ON ALL TABLES IN SCHEMA dw TO shipping_reader')
            cur.execute('ALTER DEFAULT PRIVILEGES IN SCHEMA dw GRANT SELECT ON TABLES TO shipping_reader')
        print('Configured shipping_reader with SELECT privileges on dw schema only')
    finally:connection.close()


if __name__=='__main__':create_reader()
