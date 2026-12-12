"""Seed three MongoDB collections with nested shipping documents and useful indexes."""
import argparse
from pymongo import MongoClient, ReplaceOne
from src.config import Config
from src.synthetic import make_relational, make_mongo

COLLECTION_KEYS={'tracking_events':'event_id','service_tickets':'ticket_id','customs_documents':'document_id'}


def seed_mongo(reset=False, count=5500):
    cfg=Config();data=make_mongo(make_relational(count=count))
    client=MongoClient(cfg.mongo_uri,serverSelectionTimeoutMS=10000)
    try:
        client.admin.command('ping')
        db=client[cfg.mongo_database]
        summary={}
        for col,docs in data.items():
            collection=db[col];unique=COLLECTION_KEYS[col]
            if reset: collection.delete_many({})
            collection.create_index(unique,unique=True)
            collection.create_index([('shipment_code',1)])
            if col=='tracking_events': collection.create_index([('location.region',1),('recorded_at',-1)])
            if col=='service_tickets': collection.create_index([('category',1),('severity',1)])
            if col=='customs_documents': collection.create_index([('classification.sensitivity',1)])
            for i in range(0,len(docs),600):
                batch=docs[i:i+600]
                collection.bulk_write([ReplaceOne({unique:d[unique]},d,upsert=True) for d in batch],ordered=False)
            summary[col]=collection.count_documents({})
        print('MongoDB collections:',summary)
        print('Aggregation - tickets by issue category:',list(db.service_tickets.aggregate([
           {'$group':{'_id':'$category','count':{'$sum':1}}}, {'$sort':{'count':-1}}])))
        return summary
    finally: client.close()


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--reset',action='store_true');ap.add_argument('--count',type=int,default=5500)
    args=ap.parse_args();seed_mongo(args.reset,args.count)
