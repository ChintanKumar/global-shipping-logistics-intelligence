"""Test deterministic, sufficiently large operational and document datasets."""
from src.synthetic import make_relational, make_mongo, make_external


def test_seed_reproducible():
    first=make_relational(seed=42,count=200)
    second=make_relational(seed=42,count=200)
    assert first['shipments']==second['shipments']
    assert len(first['shipments'])==200
    assert len(first['ports'])>=20
    assert len(first['routes'])>=100


def test_integrity_and_volume():
    data=make_relational(seed=42,count=5500)
    assert len(data['shipments'])>=5000
    assert sum(len(v) for v in data.values())>=5000
    customer_ids={r[0] for r in data['customers']}
    route_ids={r[0] for r in data['routes']}
    shipment_ids={r[0] for r in data['shipments']}
    assert all(row[2] in customer_ids and row[5] in route_ids for row in data['shipments'])
    assert all(c[2] in shipment_ids for c in data['containers'])
    assert all(f[1] in shipment_ids for f in data['freight_charges'])
    mongo=make_mongo(data)
    assert len(mongo)>=3
    assert sum(len(v) for v in mongo.values())>=1000
    assert len({r['event_id'] for r in mongo['tracking_events']})==len(mongo['tracking_events'])
    assert isinstance(mongo['service_tickets'][0]['details'],dict)


def test_external_sources_created(tmp_path):
    counts=make_external(tmp_path)
    assert counts['port_congestion_rows']>100
    assert counts['fuel_price_rows']>50
    assert (tmp_path/'port_congestion.csv').exists()
    assert (tmp_path/'regional_fuel_prices.csv').exists()
