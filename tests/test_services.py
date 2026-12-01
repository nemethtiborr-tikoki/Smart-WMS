"""Pure transactional integration tests; run in venv with pytest (test dependency)."""
from decimal import Decimal
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
import pytest
from models import Base, Warehouse, Location, Product, User, Stock, Movement
from services import process, inventory, StockError, recommend

@pytest.fixture
def db():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.add_all([User(username='test',password_hash='x'),Warehouse(code='H',name='Hlavný'),Product(sku='SKU-1',name='Produkt',unit='ks',preferred_zone='A')]);s.flush()
        s.add_all([Location(warehouse_id=1,code='A01',zone='A',capacity=3),Location(warehouse_id=1,code='B01',zone='B',capacity=3)]);s.commit()
        yield s
    engine.dispose()

def test_receipt_move_issue(db):
    process(db,'receipt',1,'10',1,dest_id=1);db.commit()
    process(db,'transfer',1,'4',1,source_id=1,dest_id=2);db.commit()
    process(db,'issue',1,'3',1,source_id=2);db.commit()
    stocks={(s.location_id,s.lot):s.qty for s in db.scalars(select(Stock))}
    assert stocks[(1,'')]==Decimal(6)
    assert stocks[(2,'')]==Decimal(1)
    assert len(db.scalars(select(Movement)).all())==3

def test_negative_stock_rejected(db):
    with pytest.raises(StockError):process(db,'issue',1,'1',1,source_id=1)
    db.rollback()

def test_inventory_records_adjustment(db):
    process(db,'receipt',1,'10',1,dest_id=1);db.commit()
    row=inventory(db,1,1,'',Decimal(8),1);db.commit()
    assert row.delta==Decimal(-2)
    assert db.scalar(select(Stock).where(Stock.location_id==1)).qty==8

def test_recommend_prefers_zone(db):
    assert recommend(db,1)[0][1].code=='A01'

def test_blocked_location(db):
    loc=db.get(Location,1);loc.blocked=True;db.commit()
    with pytest.raises(StockError):process(db,'receipt',1,'10',1,dest_id=1)
    db.rollback()
