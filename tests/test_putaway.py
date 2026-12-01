from decimal import Decimal
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
import pytest
from models import Base, Warehouse, Product, Location, User, Stock, MapObject, RackLayout, RackSlot, PutawayRule
from services import process, recommend_detailed, StockError

@pytest.fixture
def db():
    engine=create_engine('sqlite://', connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        w=Warehouse(code='A',name='Sklad'); p=Product(sku='SKU',name='Produkt',preferred_zone='PICK'); other=Product(sku='OTH',name='Iný')
        u=User(username='t',password_hash='x');session.add_all([w,p,other,u]);session.flush()
        session.add_all([Location(warehouse_id=w.id,code='A-01',zone='PICK',capacity=1),Location(warehouse_id=w.id,code='A-02',zone='PICK',capacity=2),Location(warehouse_id=w.id,code='A-03',zone='RES',capacity=1)])
        session.commit();yield session
    engine.dispose()

def test_filled_slot_reused_for_same_lot(db):
    process(db,'receipt',1,5,1,dest_id=1,lot='L1');db.commit()
    results=recommend_detailed(db,1,lot='L1')
    a=next(x for x in results if x['location'].id==1)
    assert a['exact_lot'] and a['free_slots']==0
    assert all(x['location'].id!=1 for x in recommend_detailed(db,1,lot='L2'))

def test_blocked_position_never_suggested(db):
    db.get(Location,1).blocked=True;db.commit()
    assert 1 not in [r['location'].id for r in recommend_detailed(db,1)]

def test_mixed_products_rule(db):
    process(db,'receipt',2,3,1,dest_id=2,lot='B');db.commit()
    db.add(PutawayRule(warehouse_id=1,zone='PICK',disallow_mixed=True));db.commit()
    assert 2 not in [r['location'].id for r in recommend_detailed(db,1,lot='A')]

def test_level_rule(db):
    r=MapObject(warehouse_id=1,code='R',kind='rack');db.add(r);db.flush()
    db.add_all([RackLayout(rack_id=r.id,levels=4,bays=4),RackSlot(rack_id=r.id,location_id=1,level=3,bay=1),PutawayRule(warehouse_id=1,zone='PICK',preferred_min_level=1,preferred_max_level=2)])
    db.commit()
    assert 1 not in [x['location'].id for x in recommend_detailed(db,1)]

def test_invalid_quantity(db):
    with pytest.raises(StockError):recommend_detailed(db,1,qty='0')

def test_creation_of_rules_table_is_non_destructive(db):
    assert db.scalar(select(Stock)) is None
    assert db.scalar(select(PutawayRule)) is None
