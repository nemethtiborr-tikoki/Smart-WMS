"""v1.4: warehouse task workflow."""
from sqlalchemy import select
from models import Task, TaskInfo, TaskEvent, Stock, User, Location, LocationDimensions
from services import process, inventory, recommend_detailed, StockError
from test_v133 import db, client, post, qty, PASSWORD  # noqa: F401 (db is a fixture)
import pytest


def stock(db, lid=2, amount=10):
    process(db, 'receipt', 1, amount, 1, dest_id=lid)
    db.commit()


def reserved(db, lid=2):
    db.expire_all()
    return db.scalar(select(Stock.reserved).where(Stock.location_id == lid, Stock.product_id == 1))


def task(db, tid=1):
    db.expire_all()
    return db.get(Task, tid)


def add_user(db, name, role='operator'):
    from werkzeug.security import generate_password_hash
    u = User(username=name, role=role, password_hash=generate_password_hash(PASSWORD))
    db.add(u); db.commit()
    return u


def issue(c, amount=4, **more):
    return post(c, '/tasks', kind='issue', product_id='1', source_id='2', qty=str(amount), **more)


def test_auto_assignment_balances_operators(db):
    stock(db)
    second = add_user(db, 'op2')
    c = client()
    for _ in range(3):
        issue(c, 1)
    owners = [t.assigned_id for t in db.scalars(select(Task).order_by(Task.id))]
    assert owners == [2, second.id, 2]
    assert task(db).status == 'assigned'


def test_no_operator_leaves_task_new(db):
    stock(db)
    db.get(User, 2).active = False
    db.commit()
    issue(client())
    assert task(db).status == 'open' and task(db).assigned_id is None


def test_reservation_blocks_double_planning_and_direct_issue(db):
    stock(db)
    c = client()
    issue(c, 7)
    issue(c, 7)
    assert reserved(db) == 7 and len(db.scalars(select(Task)).all()) == 1
    with pytest.raises(StockError):
        process(db, 'issue', 1, 4, 1, source_id=2)
    db.rollback()
    with pytest.raises(StockError):
        inventory(db, 1, 2, '', 6, 1)
    db.rollback()
    post(c, '/tasks/1/cancel')
    assert reserved(db) == 0 and task(db).status == 'cancelled'


def test_operator_must_scan_then_completes(db):
    stock(db)
    admin = client()
    post(admin, '/tasks', kind='transfer', product_id='1', source_id='2', dest_id='3', qty='4', pallet_height_cm='50')
    assert task(db) is None                     # destination has no max height yet
    db.add(LocationDimensions(location_id=3, max_height_cm=200)); db.commit()
    post(admin, '/tasks', kind='transfer', product_id='1', source_id='2', dest_id='3', qty='4', pallet_height_cm='50')
    op = client('op')
    post(op, '/tasks/1/complete')
    assert task(db).status == 'assigned' and qty(db, 2) == 10
    post(op, '/tasks/1/confirm', which='source', code='zle')
    assert task(db).status == 'assigned'
    post(op, '/tasks/1/confirm', which='source', code='b')
    post(op, '/tasks/1/complete')
    assert task(db).status == 'in_progress'     # destination still missing
    post(op, '/tasks/1/confirm', which='dest', code='LOC:3')
    post(op, '/tasks/1/complete')
    assert task(db).status == 'done'
    assert qty(db, 2) == 6 and qty(db, 3) == 4 and reserved(db) == 0
    actions = [e.action for e in db.scalars(select(TaskEvent).order_by(TaskEvent.id))]
    assert actions == ['create', 'assign', 'start', 'scan', 'scan', 'done']
    assert db.get(TaskInfo, 1).started_at is not None


def test_operator_cannot_work_foreign_task(db):
    stock(db)
    add_user(db, 'op2')
    issue(client())                              # goes to op
    other = client('op2')
    for url, data in (('start', {}), ('confirm', {'which': 'source', 'code': 'B'}), ('complete', {}), ('take', {})):
        post(other, f'/tasks/1/{url}', **data)
    assert task(db).status == 'assigned' and task(db).assigned_id == 2
    assert post(other, '/tasks/1/cancel').status_code == 403


def test_operator_cannot_choose_assignee_but_can_take_from_queue(db):
    stock(db)
    other = add_user(db, 'op2')
    admin = client()
    issue(admin, 1, assignee='')
    assert task(db).assigned_id is None
    post(client('op2'), '/tasks/1/take')
    assert task(db).assigned_id == other.id
    issue(client('op'), 1, assignee=str(other.id))
    assert task(db, 2).assigned_id == 2          # balanced automatically instead


def test_manager_completes_without_scan(db):
    stock(db)
    admin = client()
    issue(admin)
    post(admin, '/tasks/1/complete')
    assert task(db).status == 'done' and qty(db, 2) == 6
    assert 'bez skenu' in admin.get('/tasks/1').get_data(as_text=True)


def test_legacy_task_without_details_still_works(db):
    stock(db)
    db.add(Task(kind='issue', product_id=1, source_id=2, qty=3))
    db.commit()
    admin = client()
    assert admin.get('/tasks/1').status_code == 200
    assert admin.get('/tasks').status_code == 200
    post(admin, '/tasks/1/complete')
    assert task(db).status == 'done' and qty(db, 2) == 7


def test_planned_goods_occupy_slots(db):
    db.add(LocationDimensions(location_id=1, max_height_cm=200)); db.commit()
    admin = client()
    base = dict(kind='receipt', dest_id='1', qty='1', pallet_height_cm='50')  # capacity 1
    post(admin, '/tasks', product_id='1', **base)
    post(admin, '/tasks', product_id='2', **base)
    assert len(db.scalars(select(Task)).all()) == 1
    assert 1 not in [r['location'].id for r in recommend_detailed(db, 2, warehouse_id=1)]


def test_operations_page_can_plan_a_task(db):
    stock(db)
    op = client('op')
    r = post(op, '/operations', kind='issue', product_id='1', source_id='2', qty='2', as_task='1')
    assert r.headers['Location'].endswith('/tasks/1')
    assert qty(db, 2) == 10 and reserved(db) == 2


def test_deactivation_returns_tasks_to_queue(db):
    stock(db)
    admin = client()
    issue(admin)
    post(admin, '/users/2', role='operator', password='')   # active unchecked
    assert task(db).assigned_id is None and task(db).status == 'open'
    assert reserved(db) == 4


def test_plan_distribute_and_views(db):
    stock(db)
    admin = client()
    issue(admin, 1, assignee='')
    issue(admin, 1, assignee='', priority='1', due_date='2020-01-01')
    html = admin.get('/tasks').get_data(as_text=True)
    assert html.index('#2</a>') < html.index('#1</a>') and 'Po termíne' in html
    post(admin, '/tasks/distribute')
    assert task(db, 1).assigned_id == 2 and task(db, 2).assigned_id == 2
    post(admin, '/tasks/1/plan', priority='2', due_date='2027-02-01', assignee='1')
    assert task(db, 1).assigned_id == 1 and db.get(TaskInfo, 1).priority == 2
    assert client('view').get('/tasks').status_code == 403
    for url in ('/tasks?view=mine', '/tasks?view=closed', '/operations', '/mobile', '/users', '/stock'):
        assert admin.get(url).status_code == 200, url


def test_upgrade_reserves_stock_for_legacy_tasks(db):
    from tasking import adopt_legacy_tasks
    stock(db)
    db.add_all([Task(kind='issue', product_id=1, source_id=2, qty=8),
                Task(kind='issue', product_id=1, source_id=2, qty=5)])
    db.commit()
    adopt_legacy_tasks(db); db.commit()
    adopt_legacy_tasks(db); db.commit()                   # running twice changes nothing
    assert reserved(db) == 8
    assert db.get(TaskInfo, 2).reserved_qty == 0
    post(client(), '/tasks/1/complete')
    assert task(db).status == 'done' and qty(db, 2) == 2 and reserved(db) == 0
