"""Demonstrate MongoDB CRUD safely on a throwaway record (then remove it)."""
from pymongo import MongoClient
from src.config import Config


def demo():
    cfg=Config();cli=MongoClient(cfg.mongo_uri)
    try:
        col=cli[cfg.mongo_database]['service_tickets']
        marker='TKT-DEMO-CRUD'
        col.update_one({'ticket_id':marker},{'$set':{
            'ticket_id':marker,'shipment_code':'SHP-000001','category':'Documentation',
            'details':{'summary':'Synthetic CRUD demo record','resolution_hours':0},
            'status':'Open','tags':['demo']}},upsert=True)
        assert col.find_one({'ticket_id':marker})
        col.update_one({'ticket_id':marker},{'$set':{'status':'Resolved'}})
        assert col.find_one({'ticket_id':marker})['status']=='Resolved'
        col.delete_one({'ticket_id':marker})
        assert col.find_one({'ticket_id':marker}) is None
        print('MongoDB CRUD demo completed: Create, Read, Update, Delete')
    finally: cli.close()


if __name__=='__main__': demo()
