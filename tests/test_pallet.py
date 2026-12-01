import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from models import Base,Warehouse,Location,LocationDimensions,Product,User,RackSlot,MapObject
from services import recommend_detailed, pallet_dimension, location_fits_pallet, StockError

@pytest.fixture
def db():
    engine=create_engine('sqlite://', connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        w=Warehouse(code='S',name='Sklad');p=Product(sku='SKU',name='Test');u=User(username='t',password_hash='x')
        session.add_all([w,p,u]);session.flush()
        a=Location(warehouse_id=w.id,code='A',capacity=1)
        b=Location(warehouse_id=w.id,code='B',capacity=1)
        c=Location(warehouse_id=w.id,code='C',capacity=1)
        session.add_all([a,b,c]);session.flush()
        session.add_all([LocationDimensions(location_id=a.id,width_cm=80,depth_cm=120,max_height_cm=150), LocationDimensions(location_id=b.id,width_cm=80,depth_cm=120,max_height_cm=200)])
        session.commit();yield session
    engine.dispose()

def test_pallet_height_restricts_locations(db):
    ids=[r['location'].code for r in recommend_detailed(db,1,pallet_height_cm=170)]
    assert ids==['B']
    assert {r['location'].code for r in recommend_detailed(db,1,pallet_height_cm=150)}=={'A','B'}

def test_width_and_depth_restrict_locations(db):
    assert recommend_detailed(db,1,pallet_height_cm=140,pallet_width_cm=81)==[]
    assert recommend_detailed(db,1,pallet_height_cm=140,pallet_depth_cm=121)==[]

def test_missing_dimension_is_not_compatible(db):
    assert not location_fits_pallet(db,3,height_cm=100)

def test_height_changes_checked_again(db):
    assert location_fits_pallet(db,2,height_cm=190)
    db.get(LocationDimensions,2).max_height_cm=150
    assert not location_fits_pallet(db,2,height_cm=190)

def test_rejects_bad_dimensions():
    for value in ['0','-1','NaN','Infinity','1001','12.345']:
        with pytest.raises(StockError):pallet_dimension(value)

def test_old_tables_still_exist(db):
    assert db.get(Location,1).code=='A'
