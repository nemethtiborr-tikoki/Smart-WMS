"""Atomic stock ledger. Quantities use the product's own unit; slot capacity is number of distinct SKU/lot rows."""
from decimal import Decimal, InvalidOperation
from sqlalchemy import select, func
from models import Stock, Movement, Location, Product, Audit, Count, PutawayRule, RackSlot, RackLayout, LocationDimensions, LocationFloor, Task

class StockError(ValueError): pass

ACTIVE_TASKS=('open','assigned','in_progress')

def pending_incoming(db):
    """(location, product, lot) of goods that unfinished tasks will still bring."""
    return [tuple(r) for r in db.execute(select(Task.dest_id,Task.product_id,Task.lot).where(Task.status.in_(ACTIVE_TASKS),Task.dest_id.is_not(None)))]

def amount(value, positive=True):
    try:
        d=Decimal(str(value).replace(',','.'))
    except (InvalidOperation,TypeError): raise StockError('Neplatné množstvo.')
    if not d.is_finite() or (positive and d<=0) or (not positive and d<0) or d.as_tuple().exponent < -3 or d>Decimal('99999999999'): raise StockError('Množstvo musí byť kladné s max. 3 desatinnými miestami.')
    return d

def safe_lot(v): return (v or '').strip()[:100]

def lock_locations(db, ids, incoming=()):
    """Lock rows in a fixed order. Blocked positions refuse only incoming goods."""
    for lid in sorted({i for i in ids if i is not None}):
        loc=db.execute(select(Location).where(Location.id==lid).with_for_update()).scalar_one_or_none()
        if not loc: raise StockError('Skladová pozícia neexistuje.')
        if loc.blocked and lid in incoming: raise StockError(f'Pozícia {loc.code} je blokovaná, nedá sa na ňu prijímať.')

def stock_row(db,pid,lid,lot):
    return db.execute(select(Stock).where(Stock.product_id==pid,Stock.location_id==lid,Stock.lot==lot).with_for_update()).scalar_one_or_none()

def can_fit(db,lid,pid,lot,allow_blocked=False):
    loc=db.get(Location,lid)
    if loc.blocked and not allow_blocked: raise StockError('Pozícia je blokovaná.')
    existing=stock_row(db,pid,lid,lot)
    # A row with zero quantity no longer holds a slot, so capacity must be checked again.
    if existing and existing.qty>0: return existing
    used=db.execute(select(func.count(Stock.id)).where(Stock.location_id==lid,Stock.qty>0)).scalar_one()
    if used>=loc.capacity: raise StockError('Pozícia nemá voľný skladový slot.')
    return existing

def process(db,kind,pid,qty,user_id,source_id=None,dest_id=None,lot='',reference='',note=''):
    qty=amount(qty)
    lot=safe_lot(lot)
    product=db.get(Product,int(pid))
    if not product or not product.active: raise StockError('Neplatná alebo neaktívna skladová karta.')
    if kind not in ('receipt','issue','transfer','adjust_in','adjust_out'): raise StockError('Neplatný typ pohybu.')
    if kind in ('issue','adjust_out') and source_id is None: raise StockError('Vyber zdrojovú pozíciu.')
    if kind in ('receipt','adjust_in') and dest_id is None: raise StockError('Vyber cieľovú pozíciu.')
    if kind=='transfer' and (not source_id or not dest_id or source_id==dest_id): raise StockError('Pre presun vyber dve rôzne pozície.')
    lock_locations(db,[source_id,dest_id],incoming=() if kind=='adjust_in' else (dest_id,))
    if source_id is not None:
        src=stock_row(db,int(pid),int(source_id),lot)
        if not src or src.qty-src.reserved<qty: raise StockError('Na zdrojovej pozícii nie je dostatok voľnej zásoby (časť môže byť rezervovaná úlohami).')
        src.qty-=qty
    if dest_id is not None:
        dst=can_fit(db,int(dest_id),int(pid),lot,allow_blocked=kind=='adjust_in')
        if dst: dst.qty+=qty
        else: db.add(Stock(product_id=int(pid),location_id=int(dest_id),lot=lot,qty=qty,reserved=0))
    movement=Movement(kind=kind,product_id=int(pid),qty=qty,lot=lot,source_id=source_id,dest_id=dest_id,reference=(reference or '')[:100],note=(note or '')[:2000],user_id=user_id)
    db.add(movement)
    db.flush()
    db.add(Audit(user_id=user_id,action=kind,detail=f'p={pid}, qty={qty}, from={source_id}, to={dest_id}, movement={movement.id}'))
    return movement

def inventory(db,pid,lid,lot,actual,user_id):
    actual=amount(actual,positive=False)
    lock_locations(db,[lid])
    current=stock_row(db,pid,lid,safe_lot(lot))
    old=current.qty if current else Decimal('0')
    reserved=current.reserved if current else Decimal('0')
    if actual<reserved: raise StockError('Skutočné množstvo je nižšie než rezervované úlohami. Najprv zruš alebo dokonči príslušnú úlohu.')
    delta=actual-old
    mov=None
    if delta:
        if delta>0: mov=process(db,'adjust_in',pid,delta,user_id,dest_id=lid,lot=lot,reference='INVENTURA')
        else: mov=process(db,'adjust_out',pid,-delta,user_id,source_id=lid,lot=lot,reference='INVENTURA')
    row=Count(product_id=pid,location_id=lid,lot=safe_lot(lot),expected=old,actual=actual,delta=delta,user_id=user_id,movement_id=mov.id if mov else None)
    db.add(row)
    db.add(Audit(user_id=user_id,action='inventory',detail=f'p={pid}, loc={lid}, {old} -> {actual}'))
    return row

def pallet_dimension(value, field='Rozmer'):
    try:
        val=Decimal(str(value).strip().replace(',','.'))
    except (InvalidOperation,TypeError):
        raise StockError(f'{field}: zadaj platné číslo v cm.')
    if not val.is_finite() or not (Decimal('0') < val <= Decimal('1000')) or val.as_tuple().exponent < -1:
        raise StockError(f'{field}: zadaj hodnotu 0,1 až 1000 cm (max. 1 desatinné miesto).')
    return val

def location_fits_pallet(db, location_id, *, height_cm, width_cm=80, depth_cm=120):
    dimensions=db.get(LocationDimensions, location_id)
    # Unknown physical size must never be treated as compatible.
    return bool(dimensions and dimensions.max_height_cm is not None
                and Decimal(dimensions.width_cm)>=Decimal(width_cm)
                and Decimal(dimensions.depth_cm)>=Decimal(depth_cm)
                and Decimal(dimensions.max_height_cm)>=Decimal(height_cm))

def recommend_detailed(db, pid, *, lot='', warehouse_id=None, qty='1', pallet_height_cm=None, pallet_width_cm=80, pallet_depth_cm=120):
    """Rank feasible storage slots. Capacity is DISTINCT SKU/lot slots, not kg or pieces.

    This is guidance only: final putaway is revalidated by process() under row locks.
    Score is a deterministic heuristic, not routing or physical volume optimization.
    """
    amount(qty)
    if pallet_height_cm is not None:
        pallet_height_cm=pallet_dimension(pallet_height_cm,'Výška palety')
        pallet_width_cm=pallet_dimension(pallet_width_cm,'Šírka palety')
        pallet_depth_cm=pallet_dimension(pallet_depth_cm,'Hĺbka palety')
    product=db.get(Product,int(pid))
    if not product or not product.active: return []
    lot=safe_lot(lot)
    query=select(Location).where(Location.blocked.is_(False))  # no new goods on blocked positions
    if warehouse_id is not None:query=query.where(Location.warehouse_id==int(warehouse_id))
    locs=db.scalars(query.order_by(Location.warehouse_id,Location.code)).all()
    if not locs:return []
    stocks=db.scalars(select(Stock).where(Stock.qty>0)).all()
    slots=db.scalars(select(RackSlot)).all()
    layouts={r.rack_id:r for r in db.scalars(select(RackLayout))}
    rules={(r.warehouse_id,r.zone.casefold()):r for r in db.scalars(select(PutawayRule).where(PutawayRule.enabled.is_(True)))}
    by_location={}
    for r in stocks:by_location.setdefault(r.location_id,[]).append(r)
    # Slots already promised to unfinished tasks count as occupied.
    for lid,task_pid,task_lot in pending_incoming(db):
        rows=by_location.setdefault(lid,[])
        if not any(r.product_id==task_pid and r.lot==task_lot for r in rows):
            rows.append(Stock(product_id=task_pid,location_id=lid,lot=task_lot))
    slot_by_loc={s.location_id:s for s in slots}
    floors={f.location_id:f.level for f in db.scalars(select(LocationFloor))}
    results=[]
    for loc in locs:
        if pallet_height_cm is not None and not location_fits_pallet(db,loc.id,height_cm=pallet_height_cm,width_cm=pallet_width_cm,depth_cm=pallet_depth_cm):
            continue
        rows=by_location.get(loc.id,[])
        occupied=len(rows)
        exact=any(r.product_id==product.id and r.lot==lot for r in rows)
        same_product=any(r.product_id==product.id for r in rows)
        remaining=max(0,int(loc.capacity)-occupied)
        if remaining==0 and not exact:continue
        rule=rules.get((loc.warehouse_id,loc.zone.casefold()))
        if rule and rule.disallow_mixed and any(r.product_id!=product.id for r in rows):continue
        slot=slot_by_loc.get(loc.id)
        level=slot.level if slot else floors.get(loc.id)  # None = floor never recorded
        if rule and level is not None and not (rule.preferred_min_level<=level<=rule.preferred_max_level):continue
        zone_match=bool(product.preferred_zone and product.preferred_zone.casefold()==loc.zone.casefold())
        # Same exact SKU+lot is ideal because it does not consume another slot.
        score=20+(35 if exact else 20 if same_product else 0)+(20 if zone_match else 0)
        score+=round((remaining/max(1,int(loc.capacity)))*15)
        if rule:
            score+=round(rule.priority/10)
            if not rule.prefer_same and same_product:score-=10
        else:score+=5
        # Comfortable access to lower shelves (soft preference; never invent heights).
        if level is not None and level<=2:score+=5
        score=max(0,min(100,score))
        reasons=[]
        if exact:reasons.append('Rovnaká karta a šarža – bez nového slotu')
        elif same_product:reasons.append('Rovnaká karta – nová šarža')
        if zone_match:reasons.append('Preferovaná zóna')
        if rule:reasons.append('Pravidlo zóny')
        if slot:reasons.append(f'Regál: poschodie {slot.level}, miesto {slot.bay}')
        if pallet_height_cm is not None:
            dims=db.get(LocationDimensions,loc.id)
            spare=Decimal(dims.max_height_cm)-pallet_height_cm
            reasons.append(f'Výška palety {pallet_height_cm} cm; rezerva {spare} cm')
            # Closer fit is a mild preference, while existing zone/SKU rules dominate.
            score+=max(0, 10-min(10,int(spare/Decimal('20'))))
            score=max(0,min(100,score))
        if not reasons:reasons.append('Voľný skladový slot')
        results.append({'score':score,'location':loc,'reason':'; '.join(reasons),
                        'free_slots':remaining,'occupied_slots':occupied,'exact_lot':exact,
                        'rack_level':level,
                        'rack_bay':slot.bay if slot else None,
                        'dimensions':db.get(LocationDimensions,loc.id)})
    return sorted(results,key=lambda r:(-r['score'],r['location'].warehouse.code,r['location'].code))

def recommend(db,pid):
    """Backward-compatible interface used by v1.0 tests."""
    return [(x['score'],x['location'],x['reason']) for x in recommend_detailed(db,pid)]
