"""Atomic stock ledger. Quantities use the product's own unit; slot capacity is number of distinct SKU/lot rows."""
from decimal import Decimal, InvalidOperation
from sqlalchemy import select, func
from models import Stock, Movement, Location, Product, Audit, Count

class StockError(ValueError): pass

def amount(value, positive=True):
    try:
        d=Decimal(str(value).replace(',','.'))
    except (InvalidOperation,TypeError): raise StockError('Neplatné množstvo.')
    if not d.is_finite() or (positive and d<=0) or (not positive and d<0) or d.as_tuple().exponent < -3 or d>Decimal('99999999999'): raise StockError('Množstvo musí byť kladné s max. 3 desatinnými miestami.')
    return d

def safe_lot(v): return (v or '').strip()[:100]

def lock_locations(db, ids):
    for lid in sorted({i for i in ids if i is not None}):
        loc=db.execute(select(Location).where(Location.id==lid).with_for_update()).scalar_one_or_none()
        if not loc: raise StockError('Skladová pozícia neexistuje.')
        if loc.blocked: raise StockError(f'Pozícia {loc.code} je blokovaná.')

def stock_row(db,pid,lid,lot):
    return db.execute(select(Stock).where(Stock.product_id==pid,Stock.location_id==lid,Stock.lot==lot).with_for_update()).scalar_one_or_none()

def can_fit(db,lid,pid,lot):
    loc=db.get(Location,lid)
    if loc.blocked: raise StockError('Pozícia je blokovaná.')
    existing=stock_row(db,pid,lid,lot)
    if existing: return existing
    used=db.execute(select(func.count(Stock.id)).where(Stock.location_id==lid,Stock.qty>0)).scalar_one()
    if used>=loc.capacity: raise StockError('Pozícia nemá voľný skladový slot.')
    return None

def process(db,kind,pid,qty,user_id,source_id=None,dest_id=None,lot='',reference='',note=''):
    qty=amount(qty)
    lot=safe_lot(lot)
    product=db.get(Product,int(pid))
    if not product or not product.active: raise StockError('Neplatná alebo neaktívna skladová karta.')
    if kind not in ('receipt','issue','transfer','adjust_in','adjust_out'): raise StockError('Neplatný typ pohybu.')
    if kind in ('issue','adjust_out') and source_id is None: raise StockError('Vyber zdrojovú pozíciu.')
    if kind in ('receipt','adjust_in') and dest_id is None: raise StockError('Vyber cieľovú pozíciu.')
    if kind=='transfer' and (not source_id or not dest_id or source_id==dest_id): raise StockError('Pre presun vyber dve rôzne pozície.')
    lock_locations(db,[source_id,dest_id])
    if source_id is not None:
        src=stock_row(db,int(pid),int(source_id),lot)
        if not src or src.qty-src.reserved<qty: raise StockError('Na zdrojovej pozícii nie je dostatok voľnej zásoby.')
        src.qty-=qty
    if dest_id is not None:
        dst=can_fit(db,int(dest_id),int(pid),lot)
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
    if actual<reserved: raise StockError('Skutočné množstvo nesmie byť nižšie než rezervované.')
    delta=actual-old
    mov=None
    if delta:
        if delta>0: mov=process(db,'adjust_in',pid,delta,user_id,dest_id=lid,lot=lot,reference='INVENTURA')
        else: mov=process(db,'adjust_out',pid,-delta,user_id,source_id=lid,lot=lot,reference='INVENTURA')
    row=Count(product_id=pid,location_id=lid,lot=safe_lot(lot),expected=old,actual=actual,delta=delta,user_id=user_id,movement_id=mov.id if mov else None)
    db.add(row)
    db.add(Audit(user_id=user_id,action='inventory',detail=f'p={pid}, loc={lid}, {old} -> {actual}'))
    return row

def recommend(db,pid):
    p=db.get(Product,int(pid))
    if not p: return []
    locations=db.execute(select(Location).where(Location.blocked==False).order_by(Location.code)).scalars().all()
    stocks=db.execute(select(Stock).where(Stock.qty>0)).scalars().all()
    output=[]
    for l in locations:
        rows=[s for s in stocks if s.location_id==l.id]
        free=float(l.capacity)-len(rows)
        same=any(s.product_id==p.id for s in rows)
        if free<=0 and not same: continue
        zone_match=bool(p.preferred_zone and p.preferred_zone.lower()==l.zone.lower())
        # Deterministic heuristic, not physical-distance routing.
        score=(45 if same else 0)+(30 if zone_match else 0)+(min(max(free,0)/max(float(l.capacity),1),1)*20)+5
        output.append((round(score,1),l,'Rovnaká karta na pozícii' if same else 'Voľné miesto'))
    return sorted(output,key=lambda r:(-r[0],r[1].code))
