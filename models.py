from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import (create_engine, Column, Integer, String, Numeric, Date, DateTime, Boolean, ForeignKey, Text, UniqueConstraint, Index)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
import os

Base = declarative_base()
def now(): return datetime.now(timezone.utc)

class User(Base):
    __tablename__='users'
    id=Column(Integer,primary_key=True)
    username=Column(String(80),unique=True,nullable=False)
    password_hash=Column(String(255),nullable=False)
    role=Column(String(20),default='operator',nullable=False)
    active=Column(Boolean,default=True,nullable=False)

class LoginAttempt(Base):
    """Failed logins, shared by all web workers."""
    __tablename__='login_attempts'
    id=Column(Integer,primary_key=True)
    username=Column(String(80),nullable=False,index=True)
    created_at=Column(DateTime(timezone=True),default=now,nullable=False)

class Warehouse(Base):
    __tablename__='warehouses'
    id=Column(Integer,primary_key=True)
    code=Column(String(40),unique=True,nullable=False)
    name=Column(String(160),nullable=False)

class Location(Base):
    __tablename__='locations'
    id=Column(Integer,primary_key=True)
    warehouse_id=Column(Integer,ForeignKey('warehouses.id'),nullable=False)
    code=Column(String(80),nullable=False)
    zone=Column(String(80),default='Všeobecná',nullable=False)
    capacity=Column(Numeric(14,3),default=20,nullable=False)
    x=Column(Integer,default=0,nullable=False)
    y=Column(Integer,default=0,nullable=False)
    width=Column(Integer,default=1,nullable=False)
    height=Column(Integer,default=1,nullable=False)
    blocked=Column(Boolean,default=False,nullable=False)
    warehouse=relationship('Warehouse')
    __table_args__=(UniqueConstraint('warehouse_id','code'),)

class MapObject(Base):
    """Independent visual objects. No schema change to existing warehouse/location tables."""
    __tablename__='map_objects'
    id=Column(Integer,primary_key=True)
    warehouse_id=Column(Integer,ForeignKey('warehouses.id'),nullable=False)
    code=Column(String(80),nullable=False)
    kind=Column(String(20),nullable=False,default='rack')
    x=Column(Integer,nullable=False,default=5)
    y=Column(Integer,nullable=False,default=5)
    width=Column(Integer,nullable=False,default=16)
    height=Column(Integer,nullable=False,default=22)
    __table_args__=(UniqueConstraint('warehouse_id','code'),)

class RackLayout(Base):
    """Independent rack layout. The visual rack is a MapObject(kind='rack')."""
    __tablename__='rack_layouts'
    rack_id=Column(Integer,ForeignKey('map_objects.id'),primary_key=True)
    levels=Column(Integer,nullable=False,default=1)
    bays=Column(Integer,nullable=False,default=1)
    rack=relationship('MapObject')

class RackSlot(Base):
    """Stable mapping between an existing stock location and rack/level/bay."""
    __tablename__='rack_slots'
    id=Column(Integer,primary_key=True)
    rack_id=Column(Integer,ForeignKey('map_objects.id'),nullable=False)
    location_id=Column(Integer,ForeignKey('locations.id'),nullable=False,unique=True)
    level=Column(Integer,nullable=False)
    bay=Column(Integer,nullable=False)
    location=relationship('Location')
    rack=relationship('MapObject')
    __table_args__=(UniqueConstraint('rack_id','level','bay',name='uq_rack_level_bay'),)

class LocationFloor(Base):
    """Standalone floor of a location; rack_slots remains the authoritative rack placement."""
    __tablename__='location_floors'
    location_id=Column(Integer,ForeignKey('locations.id'),primary_key=True)
    level=Column(Integer,nullable=False,default=0)
    location=relationship('Location')

class PutawayRule(Base):
    """Warehouse/zone-level configuration. Adding this table preserves existing inventory."""
    __tablename__='putaway_rules'
    id=Column(Integer,primary_key=True)
    warehouse_id=Column(Integer,ForeignKey('warehouses.id'),nullable=False)
    zone=Column(String(80),nullable=False)
    enabled=Column(Boolean,nullable=False,default=True)
    prefer_same=Column(Boolean,nullable=False,default=True)
    disallow_mixed=Column(Boolean,nullable=False,default=False)
    preferred_min_level=Column(Integer,nullable=False,default=1)
    preferred_max_level=Column(Integer,nullable=False,default=99)
    priority=Column(Integer,nullable=False,default=50)
    warehouse=relationship('Warehouse')
    __table_args__=(UniqueConstraint('warehouse_id','zone',name='uq_putaway_rule_warehouse_zone'),)

class LocationDimensions(Base):
    """Pallet envelope in cm, separate table so old stock/location rows are not changed."""
    __tablename__='location_dimensions'
    location_id=Column(Integer,ForeignKey('locations.id'),primary_key=True)
    width_cm=Column(Numeric(8,1),nullable=False,default=80)
    depth_cm=Column(Numeric(8,1),nullable=False,default=120)
    max_height_cm=Column(Numeric(8,1),nullable=True)
    location=relationship('Location')

class TaskPallet(Base):
    """Entered pallet size recorded for smart putaway receipt tasks."""
    __tablename__='task_pallets'
    task_id=Column(Integer,ForeignKey('tasks.id'),primary_key=True)
    width_cm=Column(Numeric(8,1),nullable=False)
    depth_cm=Column(Numeric(8,1),nullable=False)
    height_cm=Column(Numeric(8,1),nullable=False)

class Product(Base):
    __tablename__='products'
    id=Column(Integer,primary_key=True)
    sku=Column(String(80),unique=True,nullable=False)
    name=Column(String(200),nullable=False)
    category=Column(String(50),default='Tovar',nullable=False)
    unit=Column(String(10),default='ks',nullable=False)
    min_qty=Column(Numeric(14,3),default=0,nullable=False)
    max_qty=Column(Numeric(14,3),default=0,nullable=False)
    preferred_zone=Column(String(80),default='',nullable=False)
    barcode=Column(String(120),default='',nullable=False)
    active=Column(Boolean,default=True,nullable=False)

class Stock(Base):
    __tablename__='stocks'
    id=Column(Integer,primary_key=True)
    product_id=Column(Integer,ForeignKey('products.id'),nullable=False)
    location_id=Column(Integer,ForeignKey('locations.id'),nullable=False)
    lot=Column(String(100),default='',nullable=False)
    qty=Column(Numeric(14,3),default=0,nullable=False)
    reserved=Column(Numeric(14,3),default=0,nullable=False)
    product=relationship('Product')
    location=relationship('Location')
    __table_args__=(UniqueConstraint('product_id','location_id','lot'),)

class Movement(Base):
    __tablename__='movements'
    id=Column(Integer,primary_key=True)
    timestamp=Column(DateTime(timezone=True),default=now,nullable=False)
    kind=Column(String(30),nullable=False)
    product_id=Column(Integer,ForeignKey('products.id'),nullable=False)
    source_id=Column(Integer,ForeignKey('locations.id'))
    dest_id=Column(Integer,ForeignKey('locations.id'))
    lot=Column(String(100),default='',nullable=False)
    qty=Column(Numeric(14,3),nullable=False)
    reference=Column(String(100),default='',nullable=False)
    note=Column(Text,default='',nullable=False)
    user_id=Column(Integer,ForeignKey('users.id'),nullable=False)
    product=relationship('Product')
    source=relationship('Location',foreign_keys=[source_id])
    dest=relationship('Location',foreign_keys=[dest_id])
    user=relationship('User')

class Task(Base):
    __tablename__='tasks'
    id=Column(Integer,primary_key=True)
    kind=Column(String(30),nullable=False)
    product_id=Column(Integer,ForeignKey('products.id'),nullable=False)
    source_id=Column(Integer,ForeignKey('locations.id'))
    dest_id=Column(Integer,ForeignKey('locations.id'))
    lot=Column(String(100),default='',nullable=False)
    qty=Column(Numeric(14,3),nullable=False)
    reference=Column(String(100),default='',nullable=False)
    status=Column(String(20),default='open',nullable=False)
    assigned_id=Column(Integer,ForeignKey('users.id'))
    created_at=Column(DateTime(timezone=True),default=now,nullable=False)
    completed_at=Column(DateTime(timezone=True))
    product=relationship('Product')
    source=relationship('Location',foreign_keys=[source_id])
    dest=relationship('Location',foreign_keys=[dest_id])
    assignee=relationship('User')
    info=relationship('TaskInfo',uselist=False)

class TaskInfo(Base):
    """Planning, timing, reservation and scan data of a task (added in 1.4)."""
    __tablename__='task_info'
    task_id=Column(Integer,ForeignKey('tasks.id'),primary_key=True)
    priority=Column(Integer,nullable=False,default=3)
    due_date=Column(Date)
    reserved_qty=Column(Numeric(14,3),nullable=False,default=0)
    created_by=Column(Integer,ForeignKey('users.id'))
    assigned_at=Column(DateTime(timezone=True))
    started_at=Column(DateTime(timezone=True))
    source_confirmed_at=Column(DateTime(timezone=True))
    dest_confirmed_at=Column(DateTime(timezone=True))

class TaskEvent(Base):
    __tablename__='task_events'
    id=Column(Integer,primary_key=True)
    task_id=Column(Integer,ForeignKey('tasks.id'),nullable=False,index=True)
    at=Column(DateTime(timezone=True),default=now,nullable=False)
    user_id=Column(Integer,ForeignKey('users.id'))
    action=Column(String(40),nullable=False)
    detail=Column(Text,default='',nullable=False)
    user=relationship('User')

class Count(Base):
    __tablename__='counts'
    id=Column(Integer,primary_key=True)
    product_id=Column(Integer,ForeignKey('products.id'),nullable=False)
    location_id=Column(Integer,ForeignKey('locations.id'),nullable=False)
    lot=Column(String(100),default='',nullable=False)
    expected=Column(Numeric(14,3),nullable=False)
    actual=Column(Numeric(14,3),nullable=False)
    delta=Column(Numeric(14,3),nullable=False)
    created_at=Column(DateTime(timezone=True),default=now,nullable=False)
    user_id=Column(Integer,ForeignKey('users.id'),nullable=False)
    movement_id=Column(Integer,ForeignKey('movements.id'))
    product=relationship('Product')
    location=relationship('Location')

class Audit(Base):
    __tablename__='audit'
    id=Column(Integer,primary_key=True)
    timestamp=Column(DateTime(timezone=True),default=now,nullable=False)
    user_id=Column(Integer,ForeignKey('users.id'))
    action=Column(String(100),nullable=False)
    detail=Column(Text,default='',nullable=False)


def make_engine():
    url=os.getenv('DATABASE_URL','sqlite:///smartwms_dev.sqlite3')
    if url.startswith('postgres://'): url='postgresql://'+url[len('postgres://'):]
    opts={'pool_pre_ping':True}
    if url.startswith('sqlite:'): opts['connect_args']={'check_same_thread':False,'timeout':30}
    return create_engine(url,**opts)

engine=make_engine()
Session=sessionmaker(bind=engine,expire_on_commit=False)
