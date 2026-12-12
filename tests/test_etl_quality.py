"""ETL validation, integration and fingerprint change-detection tests."""
import pytest
pytest.importorskip('pymongo'); pytest.importorskip('psycopg2');pytest.importorskip('mysql.connector')
import pandas as pd
from datetime import date
from src.etl import validate_shipment, fingerprint, make_integrated_rows, extract_external
from src.synthetic import make_relational


def sample():
    return {'shipment_id':1,'shipment_code':'SHP-000001','customer_id':1,'carrier_id':1,
        'vessel_id':1,'route_id':1,'ship_date':date(2026,5,1),
        'eta_date':date(2026,5,23),'delivered_date':date(2026,5,23),
        'weight_kg':1000,'declared_value_usd':5000,'status':'DELIVERED'}


def test_six_validation_rules():
    assert not validate_shipment(sample())
    for field,value,name in [('shipment_code',None,'REQUIRED_FIELD'),('weight_kg',-1,'POSITIVE_WEIGHT'),
                              ('declared_value_usd',-5,'NONNEGATIVE_VALUE'),('status','BAD','VALID_STATUS'),
                              ('eta_date',date(2026,1,1),'DATE_ORDER'),
                              ('delivered_date',date(2026,1,1),'DATE_ORDER')]:
        bad={**sample(),field:value}
        assert any(rule==name for rule,msg in validate_shipment(bad))


def test_source_hash_tracks_changes():
    original={'a':2,'b':'test'}
    assert fingerprint(original)==fingerprint({'b':'test','a':2})
    assert fingerprint(original)!=fingerprint({'a':3,'b':'test'})


def test_actual_cross_source_transformation():
    data=make_relational(count=20)
    names={'customer':['customer_id','customer_name','segment','country'],
           'carrier':['carrier_id','carrier_name','home_region','service_tier'],
           'port':['port_id','port_code','port_name','country','region'],
           'vessel':['vessel_id','vessel_name','imo_number','capacity_teu','carrier_id'],
           'route':['route_id','origin_port_id','destination_port_id','distance_nm','planned_transit_days'],
           'shipment':['shipment_id','shipment_code','customer_id','carrier_id','vessel_id','route_id',
                       'cargo_category','weight_kg','declared_value_usd','ship_date','eta_date',
                       'delivered_date','status','last_updated'],
           'freight_charge':['charge_id','shipment_id','charge_type','amount_usd','invoice_date'],
           'customs_clearance':['clearance_id','shipment_id','clearance_status','inspection_flag',
                                'held_days','cleared_date']}
    raw={k:[dict(zip(names[k],r)) for r in data[k+'s' if k+'s' in data else k]] for k in names}
    for ship in raw['shipment']:
        for field in ['ship_date','eta_date','delivered_date']:
            if ship[field] is not None:ship[field]=date.fromisoformat(ship[field])
    congestion,fuel=extract_external()
    rows,issues=make_integrated_rows(raw,{'tracking_events':{},'service_tickets':{}},congestion,fuel)
    assert len(rows)==20
    assert all(r['source_hash'] for r in rows)
    assert all(r['origin_congestion_index'] is not None for r in rows)
    assert all(r['bunker_fuel_usd_per_ton'] is not None for r in rows)
