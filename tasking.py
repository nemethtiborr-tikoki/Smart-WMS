"""Warehouse task workflow: planning, assignment, reservation, scan confirmation.

Stored statuses: open (new) -> assigned -> in_progress -> done / cancelled.
Extra task data lives in task_info / task_events, so the 1.3.3 tables are unchanged.
"""
from datetime import datetime, date
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select, func
from models import Task, TaskInfo, TaskEvent, TaskPallet, Stock, Product, Location, User, Audit, now
from services import (StockError, amount, safe_lot, lock_locations, stock_row, process,
                      location_fits_pallet, pending_incoming, ACTIVE_TASKS)

KINDS={'receipt':'Príjem','issue':'Výdaj','transfer':'Presun'}
STATUSES={'open':'Nová','assigned':'Pridelená','in_progress':'Rozpracovaná','done':'Dokončená','cancelled':'Zrušená'}
PRIORITIES={1:'Urgentná',2:'Vysoká',3:'Normálna',4:'Nízka'}
MANAGERS=('admin','manager')
TZ=ZoneInfo('Europe/Bratislava')

def today(): return datetime.now(TZ).date()

def info_for(db,task):
    """Tasks created before 1.4 have no detail row yet."""
    info=db.get(TaskInfo,task.id)
    if info is None:
        info=TaskInfo(task_id=task.id,priority=3,reserved_qty=Decimal('0'))
        db.add(info);db.flush()
    return info

def log(db,task,user_id,action,detail=''):
    db.add(TaskEvent(task_id=task.id,user_id=user_id,action=action,detail=detail[:500]))
    db.add(Audit(user_id=user_id,action='task.'+action,detail=f'úloha={task.id}; {detail}'[:500]))

def parse_priority(raw):
    try: value=int(raw or 3)
    except (ValueError,TypeError): raise StockError('Neplatná priorita.')
    if value not in PRIORITIES: raise StockError('Neplatná priorita.')
    return value

def parse_due(raw):
    raw=(raw or '').strip()
    if not raw: return None
    try: return date.fromisoformat(raw)
    except ValueError: raise StockError('Neplatný termín.')

def workload(db):
    rows=db.execute(select(Task.assigned_id,func.count(Task.id)).where(Task.status.in_(('assigned','in_progress')),Task.assigned_id.is_not(None)).group_by(Task.assigned_id)).all()
    return dict(rows)

def pick_assignee(db):
    """Active warehouse operator with the fewest unfinished tasks; ties go to the longest idle one."""
    operators=db.scalars(select(User).where(User.role=='operator',User.active.is_(True))).all()
    if not operators: return None
    load=workload(db)
    last=dict(db.execute(select(Task.assigned_id,func.max(TaskInfo.assigned_at)).join(TaskInfo,TaskInfo.task_id==Task.id).group_by(Task.assigned_id)).all())
    def key(u):
        stamp=last.get(u.id)
        return (load.get(u.id,0), stamp.replace(tzinfo=None) if stamp else datetime.min, u.id)
    return min(operators,key=key)

def assign(db,task,user,actor_id,automatic=False):
    """Give the task to `user`, or return it to the unassigned queue with user=None."""
    if task.status not in ACTIVE_TASKS: raise StockError('Úloha je už uzavretá.')
    if user is not None and (not user.active or user.role=='viewer'):
        raise StockError('Tomuto účtu sa úloha prideliť nedá.')
    info=info_for(db,task)
    if task.assigned_id!=(user.id if user else None):
        # A new worker has to start and scan again.
        info.started_at=info.source_confirmed_at=info.dest_confirmed_at=None
        task.status='assigned' if user else 'open'
    task.assigned_id=user.id if user else None
    info.assigned_at=now() if user else None
    log(db,task,actor_id,'assign',(f'pridelené: {user.username}' + (' (automaticky)' if automatic else '')) if user else 'vrátené medzi nepridelené')

def auto_assign(db,task,actor_id):
    user=pick_assignee(db)
    if user is None: return None
    assign(db,task,user,actor_id,automatic=True);db.flush()
    return user

def create_task(db,actor,kind,pid,qty,source_id=None,dest_id=None,lot='',reference='',priority=3,due=None,pallet=None,assignee='auto'):
    """pallet = (width, depth, height) in cm. assignee = 'auto', None or a user ID."""
    if kind not in KINDS: raise StockError('Neplatný typ úlohy.')
    if kind=='receipt': source_id=None
    if kind=='issue': dest_id=None
    if (kind=='receipt' and not dest_id) or (kind=='issue' and not source_id) or (kind=='transfer' and (not source_id or not dest_id or source_id==dest_id)):
        raise StockError('Doplň správne pozície.')
    product=db.get(Product,int(pid))
    if not product or not product.active: raise StockError('Neplatná alebo neaktívna skladová karta.')
    qty=amount(qty);lot=safe_lot(lot)
    lock_locations(db,[source_id,dest_id],incoming=(dest_id,))
    if dest_id:
        if pallet is None or not location_fits_pallet(db,dest_id,width_cm=pallet[0],depth_cm=pallet[1],height_cm=pallet[2]):
            raise StockError('Paleta sa do cieľovej pozície nezmestí alebo chýba nastavená maximálna výška.')
        used={(r.product_id,r.lot) for r in db.scalars(select(Stock).where(Stock.location_id==dest_id,Stock.qty>0))}
        used|={(p,l) for loc_id,p,l in pending_incoming(db) if loc_id==dest_id}
        if (product.id,lot) not in used and len(used)>=db.get(Location,dest_id).capacity:
            raise StockError('Voľné sloty cieľovej pozície sú už obsadené alebo naplánované inými úlohami.')
    reserved=Decimal('0')
    if source_id:
        row=stock_row(db,product.id,source_id,lot)
        if not row or row.qty-row.reserved<qty:
            raise StockError('Na zdrojovej pozícii nie je dosť voľnej (nerezervovanej) zásoby.')
        row.reserved+=qty;reserved=qty
    task=Task(kind=kind,product_id=product.id,source_id=source_id,dest_id=dest_id,qty=qty,lot=lot,reference=(reference or '')[:100],status='open')
    db.add(task);db.flush()
    db.add(TaskInfo(task_id=task.id,priority=priority,due_date=due,reserved_qty=reserved,created_by=actor.id));db.flush()
    if dest_id: db.add(TaskPallet(task_id=task.id,width_cm=pallet[0],depth_cm=pallet[1],height_cm=pallet[2]))
    log(db,task,actor.id,'create',f'{KINDS[kind]}, množstvo {qty}'+(f', rezervované {reserved}' if reserved else ''))
    db.flush()
    if assignee=='auto': auto_assign(db,task,actor.id)
    elif assignee:
        user=db.get(User,int(assignee))
        if user is None: raise StockError('Používateľ neexistuje.')
        assign(db,task,user,actor.id)
    return task

def may_work(task,user):
    return user.role in MANAGERS or (user.role=='operator' and task.assigned_id==user.id)

def _require_worker(task,user):
    if task.status not in ACTIVE_TASKS: raise StockError('Úloha už bola spracovaná.')
    if not may_work(task,user): raise StockError('Úloha nie je pridelená tebe. Najprv si ju prevezmi.')

def take(db,task,user):
    if task.assigned_id is not None or task.status!='open': raise StockError('Úlohu už má niekto pridelenú.')
    assign(db,task,user,user.id)

def start(db,task,user):
    if task.status=='open' and task.assigned_id is None and user.role=='operator': take(db,task,user)
    _require_worker(task,user)
    if task.assigned_id is None: assign(db,task,user,user.id)
    info=info_for(db,task)
    if task.status!='in_progress':
        task.status='in_progress';info.started_at=now()
        log(db,task,user.id,'start')

def confirm(db,task,user,which,code):
    """Scan (LOC:<id>) or typed position code of the source / destination."""
    _require_worker(task,user)
    location=task.source if which=='source' else task.dest if which=='dest' else None
    if location is None: raise StockError('Táto úloha takú pozíciu nemá.')
    code=(code or '').strip().upper()
    if code not in (f'LOC:{location.id}',location.code.upper()):
        raise StockError(f'Nesprávna pozícia. Očakávaná je {location.code} ({location.warehouse.code}).')
    start(db,task,user)
    info=info_for(db,task)
    if which=='source': info.source_confirmed_at=now()
    else: info.dest_confirmed_at=now()
    log(db,task,user.id,'scan',('zdroj ' if which=='source' else 'cieľ ')+location.code)

def missing_scans(task,info):
    missing=[]
    if task.source_id and not (info and info.source_confirmed_at): missing.append('zdrojovú')
    if task.dest_id and not (info and info.dest_confirmed_at): missing.append('cieľovú')
    return missing

def release(db,task,info):
    """Return the quantity this task reserved (tasks from 1.3.3 reserved nothing)."""
    if info.reserved_qty:
        lock_locations(db,[task.source_id])
        row=stock_row(db,task.product_id,task.source_id,task.lot)
        if row: row.reserved=max(Decimal('0'),row.reserved-info.reserved_qty)
        info.reserved_qty=Decimal('0')
        db.flush()

def complete(db,task,user):
    _require_worker(task,user)
    info=info_for(db,task)
    missing=missing_scans(task,info)
    if missing and user.role not in MANAGERS:
        raise StockError(f'Najprv naskenuj {" a ".join(missing)} pozíciu.')
    pallet=db.get(TaskPallet,task.id)
    if pallet and task.dest_id is not None and not location_fits_pallet(db,task.dest_id,height_cm=pallet.height_cm,width_cm=pallet.width_cm,depth_cm=pallet.depth_cm):
        raise StockError('Rozmery palety už nezodpovedajú cieľovej pozícii. Uprav rozmery pozície alebo zruš úlohu a zvoľ inú.')
    lock_locations(db,[task.source_id,task.dest_id],incoming=(task.dest_id,))
    release(db,task,info)
    process(db,task.kind,task.product_id,task.qty,user.id,task.source_id,task.dest_id,task.lot,task.reference,
            note=f'Úloha #{task.id}'+(f'; paleta {pallet.width_cm}x{pallet.depth_cm}x{pallet.height_cm} cm' if pallet else ''))
    if task.assigned_id is None: task.assigned_id=user.id
    task.status='done';task.completed_at=now()
    log(db,task,user.id,'done','dokončené bez skenu' if missing else 'potvrdené skenom')

def cancel(db,task,user):
    if task.status not in ACTIVE_TASKS: raise StockError('Úloha už bola spracovaná.')
    release(db,task,info_for(db,task))
    task.status='cancelled';task.completed_at=now()
    log(db,task,user.id,'cancel')

def release_user_tasks(db,user_id,actor_id):
    """Unfinished tasks of a deactivated (or read-only) account go back to the queue."""
    for task in db.scalars(select(Task).where(Task.assigned_id==user_id,Task.status.in_(ACTIVE_TASKS))).all():
        assign(db,task,None,actor_id)

def duration_minutes(task,info):
    if not (info and info.started_at and task.completed_at and task.status=='done'): return None
    return max(0,(task.completed_at.replace(tzinfo=None)-info.started_at.replace(tzinfo=None)).total_seconds()/60)

def adopt_legacy_tasks(db):
    """Once after the upgrade: reserve stock for unfinished tasks created before 1.4."""
    tasks=db.scalars(select(Task).where(Task.status.in_(ACTIVE_TASKS)).order_by(Task.id).with_for_update()).all()
    for task in tasks:
        if db.get(TaskInfo,task.id) is not None: continue
        reserved=Decimal('0')
        if task.source_id:
            db.execute(select(Location).where(Location.id==task.source_id).with_for_update())
            row=stock_row(db,task.product_id,task.source_id,task.lot)
            if row and row.qty-row.reserved>=task.qty:
                row.reserved+=task.qty;reserved=task.qty
        db.add(TaskInfo(task_id=task.id,priority=3,reserved_qty=reserved))
        detail='prevzatá z predchádzajúcej verzie'+('' if reserved or not task.source_id else '; na rezerváciu nie je dosť zásoby')
        db.add(TaskEvent(task_id=task.id,action='adopt',detail=detail))
        db.flush()
