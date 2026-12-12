"""Test AI SQL is AST-validated before reaching any database."""
import pytest
pytest.importorskip('sqlglot');pytest.importorskip('psycopg2');pytest.importorskip('pymongo');pytest.importorskip('pgvector')
from src.ai import validate_select_sql, UnsafeSQL,chunk_document

@pytest.mark.parametrize('bad',[
    'DELETE FROM dw.fact_shipment',
    'DROP TABLE dw.fact_shipment',
    'UPDATE dw.fact_shipment SET status = \'DELIVERED\'',
    'SELECT * FROM stg.shipment_snapshot',
    'SELECT * FROM information_schema.tables',
    'SELECT * FROM dw.fact_shipment; DROP TABLE dw.fact_shipment',
    'SELECT pg_sleep(50)',
    'SELECT * FROM rag.document_chunks',
    'SELECT * FROM dw.fact_shipment FOR UPDATE',
    'SELECT * FROM dw.fact_shipment -- bypass',
])
def test_dangerous_queries_blocked(bad):
    with pytest.raises(UnsafeSQL): validate_select_sql(bad)


def test_safe_star_schema_select_allowed():
    good='SELECT carrier_name, on_time_rate FROM dw.mv_carrier_scorecard ORDER BY on_time_rate LIMIT 5'
    result=validate_select_sql(good)
    assert 'SELECT' in result and 'mv_carrier_scorecard' in result


def test_no_bare_unapproved_table():
    with pytest.raises(UnsafeSQL):validate_select_sql('SELECT * FROM secret_table')


def test_overlap_chunking():
    text=' '.join('shipment'+str(i) for i in range(200))
    chunks=chunk_document(text,size=140,overlap=35)
    assert len(chunks)>5
    assert len(chunks[0])<=140
