"""Reproducible FAKE logistics dataset. No confidential production records."""
from __future__ import annotations
import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path
from .config import ROOT

PORT_DEFINITIONS = [
    ('CN_SHA','Shanghai','China','Asia Pacific'),('SG_SIN','Singapore','Singapore','Asia Pacific'),
    ('CN_NIN','Ningbo','China','Asia Pacific'),('KR_BUS','Busan','South Korea','Asia Pacific'),
    ('JP_YOK','Yokohama','Japan','Asia Pacific'),('MY_PKG','Port Klang','Malaysia','Asia Pacific'),
    ('NL_RTM','Rotterdam','Netherlands','Europe'),('DE_HAM','Hamburg','Germany','Europe'),
    ('BE_ANR','Antwerp','Belgium','Europe'),('GB_FXT','Felixstowe','United Kingdom','Europe'),
    ('ES_VAL','Valencia','Spain','Europe'),('FR_MRS','Marseille','France','Europe'),
    ('US_LAX','Los Angeles','United States','North America'),('US_LGB','Long Beach','United States','North America'),
    ('US_NYC','New York','United States','North America'),('US_SAV','Savannah','United States','North America'),
    ('CA_VAN','Vancouver','Canada','North America'),('MX_MAN','Manzanillo','Mexico','North America'),
    ('AE_JEA','Jebel Ali','UAE','Middle East'),('SA_JED','Jeddah','Saudi Arabia','Middle East'),
    ('OM_SOH','Sohar','Oman','Middle East'),('QA_HMD','Hamad','Qatar','Middle East'),
    ('BR_SAN','Santos','Brazil','South America'),('CO_CTG','Cartagena','Colombia','South America'),
    ('PE_CAL','Callao','Peru','South America'),('CL_SAI','San Antonio','Chile','South America'),
    ('ZA_DUR','Durban','South Africa','Africa'),('EG_PSD','Port Said','Egypt','Africa'),
    ('KE_MSA','Mombasa','Kenya','Africa'),('MA_TNG','Tangier Med','Morocco','Africa'),
]
REGIONS = list(dict.fromkeys(p[3] for p in PORT_DEFINITIONS))
CATEGORIES = ['Electronics', 'Machinery', 'Food', 'Automotive', 'Textiles', 'Consumer Goods']
SHIPMENT_STATUSES = ['DELIVERED', 'IN_TRANSIT', 'CUSTOMS_HOLD', 'DELAYED']


def months(start=date(2025, 10, 1), count=14):
    out=[]
    for i in range(count):
        y = start.year + (start.month - 1 + i)//12
        m = (start.month - 1 + i)%12 + 1
        out.append(date(y,m,1))
    return out


def make_relational(seed=42, count=5500):
    rng = random.Random(seed)
    ports=[(i, *pd) for i,pd in enumerate(PORT_DEFINITIONS, 1)]
    customers=[(i, f'Global Customer {i:04d}', ['Enterprise','SMB','Retail'][i%3],
                PORT_DEFINITIONS[(i*7)%len(ports)][2]) for i in range(1,351)]
    carriers=[(i, f'OceanBridge Logistics {i:02d}', REGIONS[i%len(REGIONS)],
              ['Standard','Premium'][i%2]) for i in range(1,25)]
    vessels=[(i, f'MV Horizon {i:03d}', f'SYNIMO{i:07d}', rng.randint(3500,20000), 1+(i%24))
             for i in range(1,73)]
    routes=[]
    for i in range(1,121):
        a,b=rng.sample(range(1,len(ports)+1),2)
        distance=rng.randint(600,14500)
        days=max(4,round(distance/450 + rng.randrange(3,11)))
        routes.append((i,a,b,distance,days))
    carrier_vessels={c[0]:[v for v in vessels if v[4]==c[0]] for c in carriers}
    shipments=[];containers=[];charges=[];clearances=[];track=[]
    for sid in range(1,count+1):
        route=rng.choice(routes)
        route_id,origin,dest,distance,planned_days=route
        cid=rng.randint(1,len(customers));carrier_id=rng.randint(1,len(carriers))
        vessel=rng.choice(carrier_vessels[carrier_id])
        d=date(2025,10,1)+timedelta(days=rng.randint(0,398))
        eta=d+timedelta(days=planned_days)
        status=rng.choices(SHIPMENT_STATUSES,weights=[78,13,5,4],k=1)[0]
        cargo=rng.choice(CATEGORIES)
        origin_region=PORT_DEFINITIONS[origin-1][3]
        # Synthetic delay likelihood depends on route length, seasonal conditions and cargo.
        # This creates an explainable ML signal without pretending to simulate real ocean carriers.
        delay_prob=min(0.76, 0.11 + 0.23*(distance>8500) + 0.12*(cargo=='Food')
                       + 0.10*(d.month in (7,8,9)) + 0.08*(origin_region=='Asia Pacific'))
        delay=(rng.choice([1,3,5,9,12]) if rng.random()<delay_prob
               else rng.choice([-2,-1,0,0,0]))
        delivered=eta+timedelta(days=delay) if status=='DELIVERED' else None
        if delivered is not None and delivered<d: delivered=d
        weight=round(rng.uniform(500,28500),2)
        declared=round(weight*rng.uniform(2,40),2)
        updated=datetime(2026,11,20,9,0)+timedelta(seconds=sid)
        shipments.append((sid,f'SHP-{sid:06d}',cid,carrier_id,vessel[0],route_id,cargo,weight,
                          declared,d.isoformat(),eta.isoformat(), delivered.isoformat() if delivered else None,
                          status,updated.isoformat(sep=' ')))
        cnum=1+(sid%3==0)
        for n in range(cnum):
            coid=len(containers)+1
            containers.append((coid,f'SYNCONT{coid:08d}',sid,rng.choice(['20GP','40GP','40HC']),
                              round(weight/cnum*rng.uniform(.92,1.02),2)))
        freight=round((distance*.25 + weight*.08)*rng.uniform(.8,1.25),2)
        fuel=round(freight*rng.uniform(.1,.22),2)
        charges.append((len(charges)+1,sid,'BASE_FREIGHT',freight,d.isoformat()))
        charges.append((len(charges)+1,sid,'FUEL_SURCHARGE',fuel,d.isoformat()))
        if sid%4==0:
            charges.append((len(charges)+1,sid,'CUSTOMS_FEE',round(rng.uniform(45,260),2),d.isoformat()))
        inspection=(sid%7==0)
        held_days=rng.randint(2,6) if inspection else 0
        clearance_status='HELD' if status=='CUSTOMS_HOLD' else 'CLEARED'
        clearances.append((sid,sid,clearance_status,inspection,held_days,
                           (eta+timedelta(days=held_days)).isoformat() if status=='DELIVERED' else None))
        for event_no, event_type in enumerate(['DEPARTED_ORIGIN','ARRIVED_TRANSIT','CUSTOMS_CHECK'],1):
            tid=len(track)+1
            port=origin if event_no<3 else dest
            ts=datetime.combine(d,datetime.min.time())+timedelta(days=min(planned_days,event_no*4))
            track.append((tid,sid,port,event_type,ts.isoformat(sep=' ')))
    return {'ports':ports,'customers':customers,'carriers':carriers,'vessels':vessels,
            'routes':routes,'shipments':shipments,'containers':containers,
            'freight_charges':charges,'customs_clearances':clearances,'tracking_events':track}


def make_mongo(relational, seed=42):
    rng=random.Random(seed+100)
    codes={s[0]:s[1] for s in relational['shipments']}
    ports={p[0]:p for p in relational['ports']}
    events=[]
    for tid,sid,port_id,event_type,event_time in relational['tracking_events']:
        port=ports[port_id]
        events.append({'event_id':f'EVT-{tid:07d}','shipment_code':codes[sid],
            'event_type':event_type,'recorded_at':event_time,
            'location':{'port_code':port[1],'region':port[4],'country':port[3]},
            'telemetry':{'temperature_c':round(rng.uniform(8,38),1),
                         'delay_hours':rng.randrange(0,49)},'tags':['synthetic','ocean']})
    tickets=[]
    for tid in range(1,2201):
        sid=1+((tid*29)%len(codes))
        category=rng.choice(['Delayed Delivery','Damaged Cargo','Missing Documents','Customs Query'])
        tickets.append({'ticket_id':f'TKT-{tid:06d}','shipment_code':codes[sid],
            'category':category,'severity':rng.choice(['Low','Medium','High']),
            'status':rng.choice(['Open','Resolved']),
            'created_at':(datetime(2026,6,1)+timedelta(days=tid%150)).isoformat(),
            'details':{'summary':f'Synthetic case: {category.lower()} reported for shipment {codes[sid]}.',
                       'resolution_hours':rng.randrange(2,97)},
            'tags':['service','synthetic',category.lower().replace(' ','_')]})
    customs_docs=[]
    for did in range(1,3201):
        sid=1+((did*31)%len(codes))
        doc_type=rng.choice(['Bill of Lading','Commercial Invoice','Customs Entry','Inspection Notice'])
        text=(f'{doc_type} for shipment {codes[sid]}. Customs review requires complete cargo descriptions, '
              'invoice value, origin/destination references, and manifest consistency. '
              'Hold shipments with missing paperwork and escalate to the trade compliance team.')
        customs_docs.append({'document_id':f'DOC-{did:06d}','shipment_code':codes[sid],
            'document_type':doc_type,'text':text,
            'classification':{'sensitivity':'internal','region':'global'},
            'checklist':['manifest','invoice','origin certificate']})
    return {'tracking_events':events,'service_tickets':tickets,'customs_documents':customs_docs}


def make_external(base=ROOT/'data/external', seed=42):
    rng=random.Random(seed+200)
    base=Path(base);base.mkdir(parents=True, exist_ok=True)
    start=months()
    with (base/'port_congestion.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['port_code','month','congestion_index','avg_wait_hours','weather_risk'])
        for m in start:
            for code,name,country,region in PORT_DEFINITIONS:
                cong=round(max(5,min(100,rng.gauss(48,18))),2)
                wait=round(cong*.36+rng.uniform(0,9),2)
                w.writerow([code,m.isoformat(),cong,wait,rng.choice(['Low','Medium','High'])])
    with (base/'regional_fuel_prices.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['region','month','bunker_fuel_usd_per_ton','exchange_rate_usd'])
        for m in start:
            for region in REGIONS:
                w.writerow([region,m.isoformat(),round(rng.uniform(405,795),2),1.0])
    return {'port_congestion_rows':len(start)*len(PORT_DEFINITIONS),
            'fuel_price_rows':len(start)*len(REGIONS)}
