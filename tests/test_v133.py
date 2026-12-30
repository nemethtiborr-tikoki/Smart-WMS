"""Regression tests for v1.3.3 (service layer and HTTP routes)."""
import pytest
from werkzeug.security import generate_password_hash
from sqlalchemy import select
from app import app, APP_VERSION
from models import (Base, engine, Session, User, Warehouse, Location, Product, Stock, Task,
                    LocationFloor, LocationDimensions, PutawayRule, MapObject, RackSlot)
from services import process, inventory, recommend_detailed, StockError

PASSWORD = 'dlhe-testovacie-heslo'


@pytest.fixture
def db():
    # drop_all below is destructive: refuse anything but the temporary test file.
    assert 'smartwms-test-' in str(engine.url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with Session() as s:
        for name, role in (('admin', 'admin'), ('op', 'operator'), ('view', 'viewer')):
            s.add(User(username=name, role=role, password_hash=generate_password_hash(PASSWORD)))
        s.add_all([Warehouse(code='H', name='Hlavny'), Warehouse(code='Z', name='Zalozny'),
                   Product(sku='P1', name='Prvy'), Product(sku='P2', name='Druhy')])
        s.flush()
        s.add_all([Location(warehouse_id=1, code='A', capacity=1),
                   Location(warehouse_id=1, code='B', capacity=5),
                   Location(warehouse_id=2, code='A', capacity=5)])
        s.commit()
        yield s


def client(user='admin'):
    c = app.test_client()
    c.get('/login')
    r = post(c, '/login', username=user, password=PASSWORD)
    assert r.status_code == 302
    return c


def post(c, url, **data):
    with c.session_transaction() as s:
        data['_csrf'] = s['csrf']
    return c.post(url, data=data)


def qty(db, lid, pid=1):
    db.expire_all()
    row = db.scalar(select(Stock).where(Stock.location_id == lid, Stock.product_id == pid))
    return row.qty if row else 0


def test_empty_stock_row_does_not_bypass_capacity(db):
    process(db, 'receipt', 1, 1, 1, dest_id=1)
    process(db, 'issue', 1, 1, 1, source_id=1)
    process(db, 'receipt', 2, 1, 1, dest_id=1)
    db.commit()
    with pytest.raises(StockError):
        process(db, 'receipt', 1, 1, 1, dest_id=1)


def test_ground_floor_allowed_by_rule(db):
    rack = MapObject(warehouse_id=1, code='R', kind='rack')
    db.add(rack); db.flush()
    db.add_all([RackSlot(rack_id=rack.id, location_id=2, level=0, bay=1),
                PutawayRule(warehouse_id=1, zone='Všeobecná', preferred_min_level=0, preferred_max_level=0)])
    db.commit()
    assert 2 in [r['location'].id for r in recommend_detailed(db, 1, warehouse_id=1)]
    r = post(client(), '/putaway/rules', warehouse_id='1', zone='X', priority='50', min_level='0', max_level='2')
    assert r.status_code == 302
    assert db.scalar(select(PutawayRule).where(PutawayRule.zone == 'X')) is not None


def test_rule_applies_to_floor_outside_rack(db):
    db.add_all([LocationFloor(location_id=2, level=4),
                PutawayRule(warehouse_id=1, zone='Všeobecná', preferred_min_level=0, preferred_max_level=2)])
    db.commit()
    assert 2 not in [r['location'].id for r in recommend_detailed(db, 1, warehouse_id=1)]


def test_blocked_position_can_be_emptied_and_counted(db):
    process(db, 'receipt', 1, 10, 1, dest_id=2)
    db.get(Location, 2).blocked = True
    db.commit()
    process(db, 'issue', 1, 2, 1, source_id=2)
    process(db, 'transfer', 1, 2, 1, source_id=2, dest_id=3)
    inventory(db, 1, 2, '', 9, 1)
    db.commit()
    assert qty(db, 2) == 9
    with pytest.raises(StockError):
        process(db, 'receipt', 1, 1, 1, dest_id=2)
    db.rollback()
    with pytest.raises(StockError):
        process(db, 'transfer', 1, 1, 1, source_id=3, dest_id=2)


def test_operations_rejects_adjustments(db):
    post(client('op'), '/operations', kind='adjust_in', product_id='1', dest_id='2', qty='5')
    assert qty(db, 2) == 0


def test_transfer_task_checks_pallet(db):
    db.add(LocationDimensions(location_id=2, max_height_cm=100))
    db.commit()
    process(db, 'receipt', 1, 5, 1, dest_id=3)
    db.commit()
    c = client()
    base = dict(kind='transfer', product_id='1', source_id='3', dest_id='2', qty='1')
    post(c, '/tasks', **base)
    post(c, '/tasks', pallet_height_cm='150', **base)
    assert db.scalars(select(Task)).all() == []
    post(c, '/tasks', pallet_height_cm='90', **base)
    assert len(db.scalars(select(Task)).all()) == 1


def test_direct_operation_checks_entered_pallet(db):
    db.add(LocationDimensions(location_id=2, max_height_cm=100))
    db.commit()
    c = client()
    post(c, '/operations', kind='receipt', product_id='1', dest_id='2', qty='1', pallet_height_cm='150')
    assert qty(db, 2) == 0
    post(c, '/operations', kind='receipt', product_id='1', dest_id='2', qty='1')
    assert qty(db, 2) == 1


def test_lookup_by_id_and_duplicate_code(db):
    process(db, 'receipt', 1, 7, 1, dest_id=1)
    process(db, 'receipt', 2, 3, 1, dest_id=3)
    db.commit()
    c = client()
    by_id = c.get('/lookup?q=LOC:3').get_data(as_text=True)
    assert 'P2' in by_id and 'P1' not in by_id
    by_code = c.get('/lookup?q=A').get_data(as_text=True)
    assert 'P1' in by_code and 'P2' in by_code
    assert 'lookup?q=LOC:3' in c.get('/map?w=2').get_data(as_text=True).replace('%3A', ':')


def test_new_location_coordinates_limited(db):
    post(client(), '/locations', entity='location', warehouse_id='1', code='FAR', x='99', y='99')
    assert db.scalar(select(Location).where(Location.code == 'FAR')) is None


def test_viewer_reads_but_cannot_write(db):
    c = client('view')
    for url in ('/', '/products', '/locations', '/stock', '/map'):
        assert c.get(url).status_code == 200, url
    assert post(c, '/products', sku='N', name='N').status_code == 403
    assert post(c, '/locations', entity='warehouse', code='N', name='N').status_code == 403
    assert 'href="/operations"' not in c.get('/').get_data(as_text=True)


def test_cancel_button_and_status(db):
    db.add(Task(kind='issue', product_id=1, source_id=1, qty=1))
    db.commit()
    c = client()
    assert '/tasks/1/cancel' in c.get('/tasks/1').get_data(as_text=True)
    post(c, '/tasks/1/cancel')
    assert 'Zrušená' in c.get('/tasks?view=closed').get_data(as_text=True)


def test_deactivate_and_password_reset(db):
    admin, op = client('admin'), client('op')
    post(admin, '/users/2', role='operator', active='on', password='nove-dlhe-heslo-123')
    assert op.get('/stock').status_code == 302          # old session ends
    assert post(app_client_login('op', PASSWORD), '/logout').status_code == 302
    fresh = app_client_login('op', 'nove-dlhe-heslo-123')
    assert fresh.get('/stock').status_code == 200
    post(admin, '/users/2', role='operator', password='')
    assert fresh.get('/stock').status_code == 302


def app_client_login(user, password):
    c = app.test_client()
    c.get('/login')
    post(c, '/login', username=user, password=password)
    return c


def test_admin_cannot_lock_himself_out(db):
    c = client()
    post(c, '/users/1', role='viewer', password='')
    db.expire_all()
    me = db.get(User, 1)
    assert me.role == 'admin' and me.active
    post(c, '/users/1', role='admin', active='on', password='moje-nove-heslo-123')
    assert c.get('/users').status_code == 200


def test_login_limit(db):
    c = app.test_client()
    c.get('/login')
    for _ in range(10):
        post(c, '/login', username='op', password='zle')
    assert post(c, '/login', username='op', password=PASSWORD).status_code == 200
    assert app_client_login('admin', PASSWORD).get('/stock').status_code == 200


def test_health_reports_version(db):
    assert app.test_client().get('/health').get_json()['version'] == APP_VERSION
