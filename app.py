import os, secrets, io, base64, hmac, hashlib, time
from datetime import timedelta, timezone, date
from functools import wraps
from decimal import Decimal
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, Response, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import select, func, delete
from sqlalchemy.exc import IntegrityError, DatabaseError
from models import Base, engine, Session, User, Warehouse, Location, Product, Stock, Movement, Task, Count, Audit, MapObject, RackLayout, RackSlot, LocationFloor, PutawayRule, LocationDimensions, TaskPallet, TaskInfo, TaskEvent, LoginAttempt, now
from services import process, inventory, recommend, recommend_detailed, StockError, amount, safe_lot, pallet_dimension, location_fits_pallet
import tasking
from services import ACTIVE_TASKS
from occupancy import warehouse_occupancy, location_utilization
import qrcode
import qrcode.image.svg
from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.graphics import renderSVG

APP_VERSION='1.4.0'
LOGIN_LIMIT=10
LOGIN_WINDOW=timedelta(minutes=15)

app=Flask(__name__)
app.config['SECRET_KEY']=os.getenv('SECRET_KEY') or (secrets.token_urlsafe(32) if os.getenv('APP_ENV')!='production' else None)
if not app.config['SECRET_KEY']: raise RuntimeError('Set SECRET_KEY on production')
app.config.update(SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Lax',SESSION_COOKIE_SECURE=os.getenv('APP_ENV')=='production',MAX_CONTENT_LENGTH=2*1024*1024)
# Creates missing tables only. Changes to existing tables require Alembic migrations.
try:
    Base.metadata.create_all(engine)
except DatabaseError: # both web workers may try to create a new table at the same moment
    time.sleep(2)
    Base.metadata.create_all(engine)

try:
    with Session() as startup_db:
        tasking.adopt_legacy_tasks(startup_db);startup_db.commit()
except IntegrityError: # the other web worker adopted them first
    pass

def password_version(user):
    return hmac.new(app.config['SECRET_KEY'].encode(),user.password_hash.encode(),hashlib.sha256).hexdigest()[:16]

@app.before_request
def context():
    from flask import g
    g.db=Session()
    g.user=g.db.get(User,session.get('uid')) if session.get('uid') else None
    # A password change ends all older sessions of that account.
    if g.user and not secrets.compare_digest(session.get('pv',''),password_version(g.user)):
        session.pop('uid',None);g.user=None
    if request.method in ('POST','PUT','PATCH','DELETE'):
        if not session.get('csrf') or not secrets.compare_digest(request.form.get('_csrf',''),session['csrf']): abort(400,'Neplatný bezpečnostný token.')
    if 'csrf' not in session: session['csrf']=secrets.token_urlsafe(24)

@app.teardown_request
def close(exception=None):
    from flask import g
    if hasattr(g,'db'):
        if exception: g.db.rollback()
        g.db.close()

@app.context_processor
def inject():
    from flask import g
    user=getattr(g,'user',None)
    return {'kinds':tasking.KINDS,'statuses':tasking.STATUSES,'priorities':tasking.PRIORITIES,'today':tasking.today(),
            'local':lambda d: (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(tasking.TZ).strftime('%d.%m.%Y %H:%M') if d else '—',
            'me':user,'version':APP_VERSION,'can_write':bool(user and user.role in ('admin','manager','operator')),'csrf':session.get('csrf',''),'app_name':'SmartWMS','fmt':lambda v: f'{v:,.3f}'.replace(',',' ').replace('.',',') if v is not None else '–'}

def login_required(fn):
    @wraps(fn)
    def inner(*args,**kwargs):
        from flask import g
        if not g.user or not g.user.active: return redirect(url_for('login'))
        return fn(*args,**kwargs)
    return inner

def roles(*allowed):
    def decorate(fn):
        @wraps(fn)
        @login_required
        def inner(*args,**kwargs):
            from flask import g
            if g.user.role not in allowed: abort(403)
            return fn(*args,**kwargs)
        return inner
    return decorate

def save_action(action,detail=''):
    from flask import g
    g.db.add(Audit(user_id=g.user.id if g.user else None,action=action,detail=detail))
    g.db.commit()

def getint(key,required=True):
    val=request.form.get(key,'')
    if not val:
        if required: raise StockError(f'Chýba pole {key}.')
        return None
    try: return int(val)
    except ValueError: raise StockError('Neplatné ID.')

def form_or_error(fn):
    @wraps(fn)
    def inner(*a,**k):
        from flask import g
        try:return fn(*a,**k)
        except (StockError,ValueError,IntegrityError) as e:
            g.db.rollback();flash(f'Operácia nebola uložená: {str(e)[:250]}','error')
            return redirect(request.referrer if request.referrer and request.referrer.startswith(request.host_url) else url_for('dashboard'))
    return inner

@app.route('/health')
def health():
    from flask import g
    g.db.execute(select(func.count(User.id))).scalar_one()
    return jsonify(ok=True,version=APP_VERSION)

@app.route('/setup',methods=['GET','POST'])
def setup():
    from flask import g
    if g.db.scalar(select(func.count(User.id)))>0: abort(404)
    token=os.getenv('SETUP_TOKEN','')
    if not token: abort(503,'Pred prvým spustením nastav SETUP_TOKEN.')
    if request.method=='POST':
        if not secrets.compare_digest(request.form.get('setup_token',''),token): flash('Neplatný aktivačný token.','error')
        elif len(request.form.get('password',''))<12: flash('Heslo musí mať minimálne 12 znakov.','error')
        else:
            username=request.form.get('username','admin').strip()
            if not username or len(username)>80: flash('Neplatné používateľské meno.','error')
            else:
                g.db.add(User(username=username,password_hash=generate_password_hash(request.form['password']),role='admin'))
                g.db.commit(); flash('Administrátor vytvorený. Prihlás sa.','success');return redirect(url_for('login'))
    return render_template('setup.html')

@app.route('/login',methods=['GET','POST'])
def login():
    from flask import g
    if g.db.scalar(select(func.count(User.id)))==0: return redirect(url_for('setup'))
    if request.method=='POST':
        username=request.form.get('username','')[:80]
        key=username.strip().lower()
        g.db.execute(delete(LoginAttempt).where(LoginAttempt.created_at<now()-LOGIN_WINDOW))
        failed=g.db.scalar(select(func.count(LoginAttempt.id)).where(LoginAttempt.username==key))
        if failed>=LOGIN_LIMIT:
            g.db.commit()
            flash('Príliš veľa neúspešných pokusov. Skús to znova o 15 minút.','error')
            return render_template('login.html')
        user=g.db.scalar(select(User).where(User.username==username))
        if user and user.active and check_password_hash(user.password_hash,request.form.get('password','')):
            g.db.execute(delete(LoginAttempt).where(LoginAttempt.username==key));g.db.commit()
            session.clear();session['uid']=user.id;session['pv']=password_version(user);session['csrf']=secrets.token_urlsafe(24)
            return redirect(url_for('dashboard'))
        g.db.add(LoginAttempt(username=key));g.db.commit()
        flash('Nesprávne prihlasovacie údaje.','error')
    return render_template('login.html')

@app.post('/logout')
@login_required
def logout():session.clear();return redirect(url_for('login'))

@app.get('/')
@login_required
def dashboard():
    from flask import g
    rows=g.db.execute(select(Product).where(Product.active==True).order_by(Product.name)).scalars().all()
    stocks=g.db.execute(select(Stock).where(Stock.qty>0)).scalars().all()
    total={p.id:sum((s.qty for s in stocks if s.product_id==p.id),Decimal(0)) for p in rows}
    low=[p for p in rows if total[p.id]<=p.min_qty and p.min_qty>0]
    recent=g.db.execute(select(Movement).order_by(Movement.id.desc()).limit(12)).scalars().all()
    return render_template('dashboard.html',products=rows,totals=total,low=low,recent=recent,stock_count=len(stocks))

@app.route('/products',methods=['GET','POST'])
@roles('admin','manager','operator','viewer')
@form_or_error
def products():
    from flask import g
    if request.method=='POST':
        if g.user.role=='viewer':abort(403)
        sku=request.form.get('sku','').strip().upper();name=request.form.get('name','').strip()
        unit=request.form.get('unit','ks')
        if not sku or not name or len(sku)>80 or len(name)>200:raise StockError('Zadaj platný kód a názov.')
        if unit not in ['ks','g','kg','m','l','bal']:raise StockError('Nepodporovaná jednotka.')
        p=Product(sku=sku,name=name,unit=unit,category=request.form.get('category','Tovar')[:50],min_qty=amount(request.form.get('min_qty','0'),False),max_qty=amount(request.form.get('max_qty','0'),False),preferred_zone=request.form.get('preferred_zone','').strip()[:80],barcode=request.form.get('barcode','').strip()[:120]);g.db.add(p)
        g.db.flush();g.db.add(Audit(user_id=g.user.id,action='product.create',detail=f'{p.id}:{sku}'));g.db.commit();flash('Skladová karta vytvorená.','success');return redirect(url_for('products'))
    rows=g.db.execute(select(Product).order_by(Product.name)).scalars().all()
    return render_template('products.html',products=rows)

@app.route('/products/<int:pid>/edit',methods=['GET','POST'])
@roles('admin','manager')
@form_or_error
def edit_product(pid):
    from flask import g
    p=g.db.get(Product,pid)
    if not p:abort(404)
    if request.method=='POST':
        name=request.form.get('name','').strip()
        if not name:raise StockError('Názov je povinný.')
        p.name=name[:200];p.min_qty=amount(request.form.get('min_qty','0'),False)
        p.max_qty=amount(request.form.get('max_qty','0'),False)
        p.preferred_zone=request.form.get('preferred_zone','').strip()[:80];p.active='active' in request.form
        g.db.add(Audit(user_id=g.user.id,action='product.edit',detail=str(pid)))
        g.db.commit();flash('Karta upravená.','success');return redirect(url_for('products'))
    return render_template('edit_product.html',p=p)

def parse_floor_level(raw):
    try:
        value=int(raw)
    except (ValueError,TypeError):
        raise StockError('Poschodie musí byť celé číslo od 0 do 20.')
    if not 0 <= value <= 20:raise StockError('Poschodie musí byť v rozsahu 0 až 20.')
    return value


def recorded_floor(db, lid):
    slot=db.scalar(select(RackSlot).where(RackSlot.location_id==lid))
    if slot is not None:return slot.level
    stored=db.get(LocationFloor,lid)
    return stored.level if stored is not None else 0


def change_location_floor(db, loc, new_level):
    slot=db.scalar(select(RackSlot).where(RackSlot.location_id==loc.id).with_for_update())
    if slot is not None:
        rack=db.get(MapObject,slot.rack_id)
        layout=db.get(RackLayout,slot.rack_id)
        if rack is None or layout is None:raise StockError('Regál nemá platnú konfiguráciu.')
        if new_level>layout.levels:raise StockError('Regál nemá zvolené poschodie. Najprv uprav konfiguráciu regálu.')
        other=db.scalar(select(RackSlot.id).where(RackSlot.rack_id==slot.rack_id,RackSlot.level==new_level,RackSlot.bay==slot.bay,RackSlot.id!=slot.id))
        if other is not None:raise StockError('Na tomto poschodí je rovnaké miesto už obsadené. Zmeň miesto cez detail regálu.')
        x,y=rack_slot_coordinates(rack,new_level,slot.bay,layout.levels,layout.bays)
        map_geometry(x,y,8,11)
        slot.level=new_level;loc.x=x;loc.y=y
    floor=db.get(LocationFloor,loc.id)
    if floor is None:
        floor=LocationFloor(location_id=loc.id,level=new_level)
        db.add(floor)
    else:floor.level=new_level

@app.route('/locations',methods=['GET','POST'])
@roles('admin','manager','operator','viewer')
@form_or_error
def locations():
    from flask import g
    if request.method=='POST':
        if g.user.role not in ('admin','manager'):abort(403)
        code=request.form.get('code','').strip().upper();name=request.form.get('name','').strip()
        if not code:raise StockError('Kód je povinný.')
        if request.form.get('entity')=='warehouse':
            if not name:raise StockError('Názov je povinný.')
            g.db.add(Warehouse(code=code[:40],name=name[:160]))
        else:
            x,y=int(request.form.get('x','0')),int(request.form.get('y','0'))
            if not (0<=x<=92 and 0<=y<=89):raise StockError('Súradnice mapy musia byť X 0–92 a Y 0–89.')
            l=Location(warehouse_id=getint('warehouse_id'),code=code[:80],zone=request.form.get('zone','Všeobecná')[:80],capacity=amount(request.form.get('capacity','20')),x=x,y=y,width=1,height=1)
            g.db.add(l);g.db.flush()
            floor=parse_floor_level(request.form.get('floor_level','0'))
            g.db.add(LocationFloor(location_id=l.id,level=floor))
            width=pallet_dimension(request.form.get('pallet_width_cm','80'),'Šírka pozície')
            depth=pallet_dimension(request.form.get('pallet_depth_cm','120'),'Hĺbka pozície')
            h_raw=request.form.get('max_height_cm','').strip()
            h=pallet_dimension(h_raw,'Max. výška pozície') if h_raw else None
            g.db.add(LocationDimensions(location_id=l.id,width_cm=width,depth_cm=depth,max_height_cm=h))
        g.db.commit();flash('Záznam vytvorený.','success');return redirect(url_for('locations'))
    wh=g.db.execute(select(Warehouse).order_by(Warehouse.code)).scalars().all()
    ls=g.db.execute(select(Location).order_by(Location.code)).scalars().all()
    stocks=g.db.execute(select(Stock).where(Stock.qty>0)).scalars().all()
    occupied={l.id:len([s for s in stocks if s.location_id==l.id]) for l in ls}
    return render_template('locations.html',warehouses=wh,locations=ls,occupied=occupied,dimensions={d.location_id:d for d in g.db.scalars(select(LocationDimensions)).all()},floors={**{f.location_id:f.level for f in g.db.scalars(select(LocationFloor)).all()}, **{r.location_id:r.level for r in g.db.scalars(select(RackSlot)).all()}})

@app.route('/warehouses/<int:wid>/edit', methods=['GET', 'POST'])
@roles('admin','manager')
@form_or_error
def edit_warehouse(wid):
    from flask import g
    warehouse=g.db.get(Warehouse,wid)
    if warehouse is None:abort(404)
    if request.method=='POST':
        code=request.form.get('code','').strip().upper()
        name=request.form.get('name','').strip()
        if not (1<=len(code)<=40 and 1<=len(name)<=160):raise StockError('Zadaj platný kód a názov skladu.')
        if g.db.scalar(select(Warehouse.id).where(Warehouse.code==code,Warehouse.id!=wid)) is not None:
            raise StockError('Kód skladu už existuje.')
        old=f'{warehouse.code} / {warehouse.name}'
        warehouse.code=code; warehouse.name=name
        g.db.add(Audit(user_id=g.user.id,action='warehouse.edit',detail=f'id={wid};pred={old};po={code} / {name}'))
        g.db.commit();flash('Sklad bol upravený.','success')
        return redirect(url_for('locations'))
    return render_template('edit_warehouse.html',warehouse=warehouse)

@app.route('/locations/<int:lid>/edit', methods=['GET', 'POST'])
@roles('admin', 'manager')
@form_or_error
def edit_location(lid):
    from flask import g
    loc = g.db.get(Location, lid)
    if loc is None:
        abort(404)
    if request.method == 'POST':
        code = request.form.get('code', '').strip().upper()
        zone = request.form.get('zone', '').strip()
        if not code or len(code) > 80:
            raise StockError('Kód pozície musí mať 1 až 80 znakov.')
        if not zone or len(zone) > 80:
            raise StockError('Zóna musí mať 1 až 80 znakov.')
        capacity = amount(request.form.get('capacity', ''), False)
        if capacity < 1 or capacity != capacity.to_integral_value():
            raise StockError('Kapacita musí byť kladný celý počet slotov.')
        x = int(request.form.get('x', ''))
        y = int(request.form.get('y', ''))
        map_geometry(x, y, 8, 11)
        if (x != loc.x or y != loc.y) and g.db.scalar(select(RackSlot.id).where(RackSlot.location_id == loc.id)) is not None:
            raise StockError('Pozícia patrí do regálu. Jej umiestnenie zmeň cez detail regálu (poschodie/miesto).')
        occupied = g.db.scalar(select(func.count(Stock.id)).where(Stock.location_id == loc.id, Stock.qty > 0)) or 0
        if capacity < occupied:
            raise StockError(f'Kapacita nesmie byť nižšia ako počet obsadených slotov ({occupied}).')
        duplicate = g.db.scalar(select(Location.id).where(Location.warehouse_id == loc.warehouse_id, Location.code == code, Location.id != loc.id))
        if duplicate is not None:
            raise StockError('V tomto sklade už existuje pozícia s rovnakým kódom.')
        new_floor=parse_floor_level(request.form.get('floor_level',str(recorded_floor(g.db,loc.id))))
        old_floor=recorded_floor(g.db,loc.id)
        old = f'{loc.code} / {loc.zone} / {loc.capacity} / {loc.x},{loc.y} / blocked={loc.blocked}; floor={old_floor}'
        loc.code = code
        loc.zone = zone
        loc.capacity = capacity
        loc.x = x
        loc.y = y
        loc.blocked = request.form.get('blocked') == 'on'
        change_location_floor(g.db,loc,new_floor)
        d=g.db.get(LocationDimensions,loc.id)
        if d is None:
            d=LocationDimensions(location_id=loc.id)
            g.db.add(d)
        d.width_cm=pallet_dimension(request.form.get('pallet_width_cm','80'),'Šírka pozície')
        d.depth_cm=pallet_dimension(request.form.get('pallet_depth_cm','120'),'Hĺbka pozície')
        h_text=request.form.get('max_height_cm','').strip()
        d.max_height_cm=pallet_dimension(h_text,'Max. výška pozície') if h_text else None
        g.db.add(Audit(user_id=g.user.id, action='location.edit', detail=f'id={lid}; pred={old}; po={code} / {zone} / {capacity} / {x},{y} / blocked={loc.blocked}'))
        g.db.commit()
        flash('Skladová pozícia bola upravená.', 'success')
        return redirect(url_for('warehouse_map', w=loc.warehouse_id) if request.form.get('return_to') == 'map' else url_for('locations'))
    occupied = g.db.scalar(select(func.count(Stock.id)).where(Stock.location_id == loc.id, Stock.qty > 0)) or 0
    return render_template('edit_location.html', loc=loc, occupied=occupied, dims=g.db.get(LocationDimensions,loc.id), floor_level=recorded_floor(g.db,loc.id), return_to=request.args.get('return_to', 'locations'))

@app.post('/locations/<int:lid>/toggle')
@roles('admin','manager')
def toggle_location(lid):
    from flask import g
    l=g.db.get(Location,lid)
    if not l:abort(404)
    l.blocked=not l.blocked;save_action('location.block',f'{lid}:{l.blocked}');return redirect(url_for('locations'))

def map_geometry(x,y,w,h):
    if not (0 <= x <= 98 and 0 <= y <= 98 and 2 <= w <= 80 and 2 <= h <= 80 and x+w <= 100 and y+h <= 100):
        raise StockError('Objekt musí byť celý v mape (rozsah 0–100 %).')

@app.get('/map')
@login_required
def warehouse_map():
    from flask import g
    wh=g.db.execute(select(Warehouse).order_by(Warehouse.id)).scalars().all()
    selected=request.args.get('w',type=int) or (wh[0].id if wh else 0)
    if selected and not g.db.get(Warehouse,selected): abort(404)
    locations=g.db.execute(select(Location).where(Location.warehouse_id==selected).order_by(Location.code)).scalars().all()
    objects=g.db.execute(select(MapObject).where(MapObject.warehouse_id==selected).order_by(MapObject.id)).scalars().all()
    stocks=g.db.execute(select(Stock).where(Stock.qty>0, Stock.location_id.in_([l.id for l in locations]))).scalars().all() if locations else []
    occupied={l.id:len([s for s in stocks if s.location_id==l.id]) for l in locations}
    can_edit=g.user.role in ('admin','manager')
    utilization, utilization_summary = warehouse_occupancy(locations, occupied)
    return render_template('map.html',warehouses=wh,selected=selected,locations=locations,objects=objects,occupied=occupied,utilization=utilization,utilization_summary=utilization_summary,can_edit=can_edit,rack_links={row.location_id:row for row in g.db.execute(select(RackSlot).where(RackSlot.rack_id.in_([o.id for o in objects if o.kind=='rack']))).scalars().all()})

@app.post('/map/objects')
@roles('admin','manager')
@form_or_error
def map_create_object():
    from flask import g
    wid=getint('warehouse_id')
    if not g.db.get(Warehouse,wid): abort(404)
    code=request.form.get('code','').strip().upper()
    kind=request.form.get('kind','')
    if not code or len(code)>80: raise StockError('Zadaj označenie objektu (max. 80 znakov).')
    if kind not in ('rack','aisle','work','wall'): raise StockError('Nepodporovaný typ objektu.')
    w=int(request.form.get('width','16')); h=int(request.form.get('height','20'))
    x=int(request.form.get('x','5')); y=int(request.form.get('y','5'))
    map_geometry(x,y,w,h)
    g.db.add(MapObject(warehouse_id=wid,code=code,kind=kind,x=x,y=y,width=w,height=h))
    g.db.add(Audit(user_id=g.user.id,action='map.object.create',detail=f'{wid}:{code}:{kind}'))
    g.db.commit()
    flash('Objekt mapy pridaný. Môžeš ho presúvať myšou.','success')
    return redirect(url_for('warehouse_map',w=wid))

@app.route('/map/objects/<int:oid>/edit',methods=['GET','POST'])
@roles('admin','manager')
@form_or_error
def edit_map_object(oid):
    from flask import g
    obj=g.db.get(MapObject,oid)
    if obj is None:abort(404)
    if request.method=='POST':
        code=request.form.get('code','').strip().upper()
        if not (1<=len(code)<=80):raise StockError('Zadaj platné označenie objektu.')
        if g.db.scalar(select(MapObject.id).where(MapObject.warehouse_id==obj.warehouse_id,MapObject.code==code,MapObject.id!=oid)) is not None:
            raise StockError('Označenie objektu už existuje.')
        x,y,w,h=[int(request.form[k]) for k in ('x','y','width','height')]
        map_geometry(x,y,w,h)
        old=f'{obj.code} / {obj.x},{obj.y} / {obj.width}x{obj.height}'
        # Zachovaj typ aj ID objektu: regál môže mať priradené pozície.
        dx,dy=x-obj.x,y-obj.y
        if obj.kind=='rack' and (dx or dy):
            bound=g.db.execute(select(RackSlot.location_id).where(RackSlot.rack_id==oid)).scalars().all()
            if bound:
                linked=g.db.execute(select(Location).where(Location.id.in_(bound)).with_for_update()).scalars().all()
                for loc in linked:
                    nx,ny=loc.x+dx,loc.y+dy
                    map_geometry(nx,ny,8,11)
                    loc.x=nx;loc.y=ny
        obj.code=code;obj.x=x;obj.y=y;obj.width=w;obj.height=h
        g.db.add(Audit(user_id=g.user.id,action='map.object.edit',detail=f'id={oid};pred={old};po={code} / {x},{y} / {w}x{h}'))
        g.db.commit();flash('Objekt mapy bol upravený.','success')
        return redirect(url_for('warehouse_map',w=obj.warehouse_id))
    return render_template('edit_map_object.html',obj=obj)

@app.post('/map/move')
@roles('admin','manager')
def map_move():
    from flask import g
    try:
        kind=request.form.get('kind','')
        obj_id=getint('id')
        x=int(request.form.get('x','')); y=int(request.form.get('y',''))
        if kind=='location':
            target=g.db.get(Location,obj_id)
            if target is None: abort(404)
            map_geometry(x,y,8,11)
            if g.db.scalar(select(RackSlot.id).where(RackSlot.location_id==obj_id)) is not None:
                raise StockError('Pozícia je priradená k regálu. Jej polohu uprav presunom celého regálu alebo ju najprv odpoj.')
            target.x=x; target.y=y
        elif kind=='object':
            target=g.db.get(MapObject,obj_id)
            if target is None: abort(404)
            map_geometry(x,y,target.width,target.height)
            # Moving a rack also moves location markers located inside its old footprint.
            if target.kind=='rack':
                dx=x-target.x; dy=y-target.y
                locs=g.db.execute(select(Location).where(Location.warehouse_id==target.warehouse_id).with_for_update()).scalars().all()
                mapping=g.db.execute(select(RackSlot).where(RackSlot.rack_id==target.id)).scalars().all()
                bound_ids={s.location_id for s in mapping}
                for loc in locs:
                    if loc.id in bound_ids or (target.x <= loc.x < target.x+target.width and target.y <= loc.y < target.y+target.height and g.db.scalar(select(RackSlot.id).where(RackSlot.location_id==loc.id)) is None):
                        nx=loc.x+dx; ny=loc.y+dy
                        map_geometry(nx,ny,8,11)
                        loc.x=nx; loc.y=ny
            target.x=x; target.y=y
        else: raise StockError('Neplatný typ presúvaného prvku.')
        g.db.add(Audit(user_id=g.user.id,action='map.move',detail=f'{kind}:{obj_id}:{x}:{y}'))
        g.db.commit()
        return jsonify(ok=True,x=x,y=y)
    except (StockError,ValueError,IntegrityError) as exc:
        g.db.rollback()
        return jsonify(ok=False,error=str(exc)[:180]),400

@app.post('/map/objects/<int:oid>/delete')
@roles('admin','manager')
@form_or_error
def map_delete_object(oid):
    from flask import g
    obj=g.db.get(MapObject,oid)
    if not obj: abort(404)
    wid=obj.warehouse_id
    links=g.db.scalar(select(func.count(RackSlot.id)).where(RackSlot.rack_id==oid)) or 0
    if links:raise StockError('Regál má priradené skladové pozície. Najprv ich odpoj v pohľade na regál.')
    layout=g.db.get(RackLayout,oid)
    if layout:g.db.delete(layout);g.db.flush()
    g.db.delete(obj)
    g.db.add(Audit(user_id=g.user.id,action='map.object.delete',detail=f'{wid}:{obj.code}'))
    g.db.commit()
    flash('Grafický objekt odstránený. Skladové zásoby a lokácie sa nemenili.','success')
    return redirect(url_for('warehouse_map',w=wid))

# Rack frontage: racks are the existing map objects. Stock locations retain original IDs.
def rack_slot_coordinates(rack, level, bay, levels, bays):
    # Compact marker position on the ground plan, not a physical 3D projection.
    x = rack.x + min(max(0, rack.width-8), int((bay-.5)*max(0,rack.width-8)/max(1,bays)))
    y = rack.y + min(max(0, rack.height-11), int((levels-level+.5)*max(0,rack.height-11)/max(1,levels)))
    return min(92,max(0,x)), min(89,max(0,y))

@app.get('/racks/<int:rid>')
@login_required
def rack_detail(rid):
    from flask import g
    rack=g.db.get(MapObject,rid)
    if rack is None or rack.kind!='rack':abort(404)
    layout=g.db.get(RackLayout,rid)
    slots=g.db.execute(select(RackSlot).where(RackSlot.rack_id==rid)).scalars().all()
    slotmap={(slot.level,slot.bay):slot for slot in slots}
    locs=g.db.execute(select(Location).where(Location.warehouse_id==rack.warehouse_id).order_by(Location.code)).scalars().all()
    linked_ids=set(g.db.execute(select(RackSlot.location_id)).scalars().all())
    unassigned=[l for l in locs if l.id not in linked_ids]
    stocks=g.db.execute(select(Stock).where(Stock.location_id.in_([s.location_id for s in slots]),Stock.qty>0)).scalars().all() if slots else []
    stock_by_location={s.location_id:[] for s in slots}
    for st in stocks:stock_by_location.setdefault(st.location_id,[]).append(st)
    utilization, utilization_summary = warehouse_occupancy([slot.location for slot in slots], {loc_id:len(items) for loc_id,items in stock_by_location.items()})
    levels=layout.levels if layout else max([s.level for s in slots],default=1)
    include_ground=any(x.level==0 for x in slots)
    bays=layout.bays if layout else max([s.bay for s in slots],default=1)
    return render_template('rack_detail.html',rack=rack,layout=layout,levels=levels,bays=bays,slots=slotmap,unassigned=unassigned,stock_by_location=stock_by_location,utilization=utilization,utilization_summary=utilization_summary,dimensions={d.location_id:d for d in g.db.scalars(select(LocationDimensions)).all()},can_edit=g.user.role in ('admin','manager'),include_ground=include_ground)

@app.post('/racks/<int:rid>/configure')
@roles('admin','manager')
@form_or_error
def rack_configure(rid):
    from flask import g
    rack=g.db.get(MapObject,rid)
    if rack is None or rack.kind!='rack':abort(404)
    levels=int(request.form.get('levels','0'));bays=int(request.form.get('bays','0'))
    if not (1<=levels<=20 and 1<=bays<=30 and levels*bays<=300):
        raise StockError('Rozsah je 1–20 poschodí a 1–30 miest na poschodí, najviac 300 pozícií.')
    existing=g.db.execute(select(RackSlot).where(RackSlot.rack_id==rid)).scalars().all()
    if any(s.level>levels or s.bay>bays for s in existing):
        raise StockError('Nové rozmery by odstránili priradené pozície. Najprv ich odpoj alebo presuň.')
    layout=g.db.get(RackLayout,rid)
    if layout is None:layout=RackLayout(rack_id=rid);g.db.add(layout)
    layout.levels=levels;layout.bays=bays
    g.db.add(Audit(user_id=g.user.id,action='rack.configure',detail=f'{rid}: {levels}x{bays}'))
    g.db.commit();flash('Rozloženie regálu uložené.','success')
    return redirect(url_for('rack_detail',rid=rid))

@app.post('/racks/<int:rid>/generate')
@roles('admin','manager')
@form_or_error
def rack_generate(rid):
    from flask import g
    rack=g.db.get(MapObject,rid);layout=g.db.get(RackLayout,rid)
    if rack is None or rack.kind!='rack' or layout is None:raise StockError('Najprv nastav počet poschodí a pozícií.')
    slots=g.db.execute(select(RackSlot).where(RackSlot.rack_id==rid)).scalars().all()
    occupied={(s.level,s.bay) for s in slots}
    existing_codes=set(g.db.execute(select(Location.code).where(Location.warehouse_id==rack.warehouse_id)).scalars().all())
    pending=[]
    for level in range(0 if request.form.get("include_ground") == "on" else 1,layout.levels+1):
        for bay in range(1,layout.bays+1):
            if (level,bay) in occupied:continue
            code=f'{rack.code}-{level:02d}-{bay:02d}'
            if len(code)>80 or code in existing_codes:
                raise StockError(f'Kód {code} už existuje alebo je príliš dlhý. Pri zhodnom kóde priraď pôvodnú pozíciu manuálne.')
            pending.append((level,bay,code));existing_codes.add(code)
    zone=request.form.get('zone','Všeobecná').strip()[:80] or 'Všeobecná'
    capacity=amount(request.form.get('capacity','1'),False)
    if capacity<1 or capacity!=capacity.to_integral_value():raise StockError('Kapacita musí byť kladný celý počet slotov.')
    width=pallet_dimension(request.form.get('pallet_width_cm','80'),'Šírka pozície')
    depth=pallet_dimension(request.form.get('pallet_depth_cm','120'),'Hĺbka pozície')
    htext=request.form.get('max_height_cm','').strip()
    mh=pallet_dimension(htext,'Max. výška pozície') if htext else None
    for level,bay,code in pending:
        x,y=rack_slot_coordinates(rack,level,bay,layout.levels,layout.bays)
        loc=Location(warehouse_id=rack.warehouse_id,code=code,zone=zone,capacity=capacity,x=x,y=y,width=1,height=1)
        g.db.add(loc);g.db.flush()
        g.db.add(LocationDimensions(location_id=loc.id,width_cm=width,depth_cm=depth,max_height_cm=mh))
        g.db.add(RackSlot(rack_id=rid,location_id=loc.id,level=level,bay=bay))
        g.db.add(LocationFloor(location_id=loc.id,level=level))
    g.db.add(Audit(user_id=g.user.id,action='rack.generate',detail=f'rack={rid}; count={len(pending)}'))
    g.db.commit();flash(f'Vytvorených {len(pending)} nových pozícií.','success')
    return redirect(url_for('rack_detail',rid=rid))

@app.post('/racks/<int:rid>/assign')
@roles('admin','manager')
@form_or_error
def rack_assign(rid):
    from flask import g
    rack=g.db.get(MapObject,rid);layout=g.db.get(RackLayout,rid)
    if rack is None or rack.kind!='rack' or layout is None:raise StockError('Najprv nastav rozloženie regálu.')
    lid=getint('location_id');level=getint('level');bay=getint('bay')
    if not(0<=level<=layout.levels and 1<=bay<=layout.bays):raise StockError('Poschodie alebo pozícia je mimo regálu.')
    loc=g.db.get(Location,lid)
    if loc is None or loc.warehouse_id!=rack.warehouse_id:raise StockError('Pozícia musí patriť k rovnakému skladu.')
    if g.db.scalar(select(RackSlot.id).where(RackSlot.location_id==lid)) is not None:raise StockError('Pozícia už je priradená k regálu. Najprv ju odpoj.')
    if g.db.scalar(select(RackSlot.id).where(RackSlot.rack_id==rid,RackSlot.level==level,RackSlot.bay==bay)) is not None:raise StockError('Toto miesto už je obsadené.')
    x,y=rack_slot_coordinates(rack,level,bay,layout.levels,layout.bays)
    loc.x=x;loc.y=y
    g.db.add(RackSlot(rack_id=rid,location_id=lid,level=level,bay=bay))
    floor=g.db.get(LocationFloor,lid)
    if floor is None:g.db.add(LocationFloor(location_id=lid,level=level))
    else:floor.level=level
    g.db.add(Audit(user_id=g.user.id,action='rack.assign',detail=f'rack={rid};location={lid};level={level};bay={bay}'))
    g.db.commit();flash('Existujúca pozícia bola priradená bez zmeny zásob.','success')
    return redirect(url_for('rack_detail',rid=rid))

@app.post('/racks/<int:rid>/slot/<int:lid>/edit')
@roles('admin','manager')
@form_or_error
def edit_rack_slot(rid,lid):
    from flask import g
    rack=g.db.get(MapObject,rid);layout=g.db.get(RackLayout,rid)
    slot=g.db.scalar(select(RackSlot).where(RackSlot.rack_id==rid,RackSlot.location_id==lid).with_for_update())
    if rack is None or rack.kind!='rack' or layout is None or slot is None:abort(404)
    level=getint('level');bay=getint('bay')
    if not (0<=level<=layout.levels and 1<=bay<=layout.bays):raise StockError('Pozícia je mimo rozloženia regálu.')
    duplicate=g.db.scalar(select(RackSlot.id).where(RackSlot.rack_id==rid,RackSlot.level==level,RackSlot.bay==bay,RackSlot.id!=slot.id))
    if duplicate is not None:raise StockError('Cieľové miesto je už obsadené.')
    loc=g.db.get(Location,lid)
    x,y=rack_slot_coordinates(rack,level,bay,layout.levels,layout.bays)
    map_geometry(x,y,8,11)
    old=f'{slot.level}-{slot.bay}'
    slot.level=level;slot.bay=bay;loc.x=x;loc.y=y
    floor=g.db.get(LocationFloor,lid)
    if floor is None:g.db.add(LocationFloor(location_id=lid,level=level))
    else:floor.level=level
    g.db.add(Audit(user_id=g.user.id,action='rack.slot.edit',detail=f'rack={rid};location={lid};pred={old};po={level}-{bay}'))
    g.db.commit();flash('Umiestnenie pozície v regáli bolo upravené.','success')
    return redirect(url_for('rack_detail',rid=rid))

@app.post('/racks/<int:rid>/unassign/<int:lid>')
@roles('admin','manager')
@form_or_error
def rack_unassign(rid,lid):
    from flask import g
    link=g.db.scalar(select(RackSlot).where(RackSlot.rack_id==rid,RackSlot.location_id==lid))
    if link is None:abort(404)
    floor=g.db.get(LocationFloor,lid)
    if floor is None:g.db.add(LocationFloor(location_id=lid,level=link.level))
    else:floor.level=link.level
    g.db.delete(link)
    g.db.add(Audit(user_id=g.user.id,action='rack.unassign',detail=f'rack={rid};location={lid}'))
    g.db.commit();flash('Pozícia odpojená od regálu, zásoby zostali nedotknuté.','success')
    return redirect(url_for('rack_detail',rid=rid))

@app.route('/operations',methods=['GET','POST'])
@roles('admin','manager','operator')
@form_or_error
def operations():
    from flask import g
    if request.method=='POST':
        kind=request.form.get('kind')
        if kind not in ('receipt','issue','transfer'):raise StockError('Neplatný typ pohybu.')
        src=getint('source_id',False);dst=getint('dest_id',False);pid=getint('product_id')
        if 'as_task' in request.form:
            task=task_from_form(kind,pid,src,dst);g.db.commit()
            flash(f'Úloha #{task.id} vytvorená. Zásoba sa zmení až po jej dokončení.','success')
            return redirect(url_for('task_detail',tid=task.id))
        height=request.form.get('pallet_height_cm','').strip()
        if height and kind!='issue':
            if not location_fits_pallet(g.db,dst,height_cm=pallet_dimension(height,'Výška palety'),width_cm=pallet_dimension(request.form.get('pallet_width_cm') or '80','Šírka palety'),depth_cm=pallet_dimension(request.form.get('pallet_depth_cm') or '120','Hĺbka palety')):
                raise StockError('Paleta sa do cieľovej pozície nezmestí alebo chýba nastavená maximálna výška.')
        process(g.db,kind,pid,request.form.get('qty',''),g.user.id,src,dst,request.form.get('lot',''),request.form.get('reference',''),request.form.get('note',''))
        g.db.commit();flash('Skladový pohyb uložený.','success');return redirect(url_for('operations'))
    ps=g.db.execute(select(Product).where(Product.active==True).order_by(Product.name)).scalars().all()
    ls=g.db.execute(select(Location).order_by(Location.code)).scalars().all()
    movements=g.db.execute(select(Movement).order_by(Movement.id.desc()).limit(60)).scalars().all()
    return render_template('operations.html',products=ps,locations=ls,movements=movements,workers=workers())

@app.route('/putaway',methods=['GET','POST'])
@roles('admin','manager','operator')
@form_or_error
def putaway():
    from flask import g
    if request.method=='POST':
        if request.form.get('action')!='create_task':raise StockError('Neznáma operácia.')
        pid=getint('product_id');dest_id=getint('dest_id')
        qty=amount(request.form.get('qty',''))
        lot=safe_lot(request.form.get('lot',''))
        wh=getint('warehouse_id',False)
        # Re-evaluate the exact chosen location. Recommendation is advisory;
        # completion will apply definitive capacity validation under locks.
        pallet_h=pallet_dimension(request.form.get('pallet_height_cm',''),'Výška palety')
        pallet_w=pallet_dimension(request.form.get('pallet_width_cm','80'),'Šírka palety')
        pallet_d=pallet_dimension(request.form.get('pallet_depth_cm','120'),'Hĺbka palety')
        choices=recommend_detailed(g.db,pid,lot=lot,warehouse_id=wh,qty=qty,pallet_height_cm=pallet_h,pallet_width_cm=pallet_w,pallet_depth_cm=pallet_d)
        if dest_id not in {x['location'].id for x in choices}:
            raise StockError('Zvolená pozícia už nie je vhodná. Obnov odporúčania.')
        task=tasking.create_task(g.db,g.user,'receipt',pid,qty,dest_id=dest_id,lot=lot,reference=request.form.get('reference',''),pallet=(pallet_w,pallet_d,pallet_h))
        g.db.add(Audit(user_id=g.user.id,action='putaway.task',detail=f'produkt={pid}, pozicia={dest_id}, mnozstvo={qty}'))
        g.db.commit()
        flash('Zaskladňovacia úloha vytvorená. Zásoba sa zvýši až po vykonaní úlohy.','success')
        return redirect(url_for('tasks'))
    ps=g.db.scalars(select(Product).where(Product.active.is_(True)).order_by(Product.name)).all()
    warehouses=g.db.scalars(select(Warehouse).order_by(Warehouse.code)).all()
    pid=request.args.get('p',type=int)
    wh=request.args.get('w',type=int)
    lot=safe_lot(request.args.get('lot',''))
    qty=request.args.get('qty','1')
    height_text=request.args.get('pallet_height_cm','').strip()
    width_text=request.args.get('pallet_width_cm','80').strip()
    depth_text=request.args.get('pallet_depth_cm','120').strip()
    results=recommend_detailed(g.db,pid,lot=lot,warehouse_id=wh,qty=qty,pallet_height_cm=height_text,pallet_width_cm=width_text,pallet_depth_cm=depth_text)[:30] if pid and height_text else []
    return render_template('putaway.html',products=ps,warehouses=warehouses,pid=pid,
                           warehouse_id=wh,lot=lot,qty=qty,results=results,pallet_height_cm=height_text,pallet_width_cm=width_text,pallet_depth_cm=depth_text)

@app.route('/putaway/rules',methods=['GET','POST'])
@roles('admin','manager')
@form_or_error
def putaway_rules():
    from flask import g
    if request.method=='POST':
        warehouse_id=getint('warehouse_id')
        wh=g.db.get(Warehouse,warehouse_id)
        if not wh:raise StockError('Sklad neexistuje.')
        zone=(request.form.get('zone') or '').strip()[:80]
        if not zone:raise StockError('Zadaj zónu.')
        priority=getint('priority')
        low=getint('min_level');high=getint('max_level')
        if not 0<=priority<=100 or not 0<=low<=high<=99:
            raise StockError('Priorita musí byť 0–100 a rozsah poschodí 0–99.')
        entry=g.db.execute(select(PutawayRule).where(PutawayRule.warehouse_id==warehouse_id,PutawayRule.zone==zone)).scalar_one_or_none()
        if entry is None:
            entry=PutawayRule(warehouse_id=warehouse_id,zone=zone)
            g.db.add(entry)
        entry.priority=priority;entry.preferred_min_level=low;entry.preferred_max_level=high
        entry.enabled=bool(request.form.get('enabled'))
        entry.prefer_same=bool(request.form.get('prefer_same'))
        entry.disallow_mixed=bool(request.form.get('disallow_mixed'))
        g.db.add(Audit(user_id=g.user.id,action='putaway.rule',detail=f'sklad={warehouse_id}, zona={zone}'))
        g.db.commit();flash('Pravidlo zaskladňovania uložené.','success')
        return redirect(url_for('putaway_rules'))
    wh=g.db.scalars(select(Warehouse).order_by(Warehouse.code)).all()
    rules=g.db.scalars(select(PutawayRule).order_by(PutawayRule.warehouse_id,PutawayRule.zone)).all()
    return render_template('putaway_rules.html',warehouses=wh,rules=rules)

@app.route('/inventory',methods=['GET','POST'])
@roles('admin','manager','operator')
@form_or_error
def inventory_page():
    from flask import g
    if request.method=='POST':
        inventory(g.db,getint('product_id'),getint('location_id'),request.form.get('lot',''),request.form.get('actual',''),g.user.id)
        g.db.commit();flash('Inventúra zaúčtovaná.','success');return redirect(url_for('inventory_page'))
    ps=g.db.execute(select(Product).where(Product.active==True).order_by(Product.name)).scalars().all()
    ls=g.db.execute(select(Location).order_by(Location.code)).scalars().all()
    counts=g.db.execute(select(Count).order_by(Count.id.desc()).limit(40)).scalars().all()
    return render_template('inventory.html',products=ps,locations=ls,counts=counts)

def workers():
    from flask import g
    return g.db.scalars(select(User).where(User.active.is_(True),User.role!='viewer').order_by(User.username)).all()

def task_from_form(kind,pid,src,dst):
    """Shared by the task page and the operations page."""
    from flask import g
    pallet=None
    if dst and kind in ('receipt','transfer'):
        pallet=(pallet_dimension(request.form.get('pallet_width_cm') or '80','Šírka palety'),
                pallet_dimension(request.form.get('pallet_depth_cm') or '120','Hĺbka palety'),
                pallet_dimension(request.form.get('pallet_height_cm',''),'Výška palety'))
    # Only managers choose the worker or the queue; everybody else gets automatic assignment.
    choice=request.form.get('assignee','auto') if g.user.role in tasking.MANAGERS else 'auto'
    if choice not in ('auto','') and not choice.isdigit():raise StockError('Neplatný používateľ.')
    return tasking.create_task(g.db,g.user,kind,pid,request.form.get('qty',''),src,dst,request.form.get('lot',''),
                               request.form.get('reference',''),tasking.parse_priority(request.form.get('priority')),
                               tasking.parse_due(request.form.get('due_date')),pallet,choice or None)

def locked_task(tid):
    from flask import g
    task=g.db.execute(select(Task).where(Task.id==tid).with_for_update()).scalar_one_or_none()
    if not task:abort(404)
    return task

def task_order(task):
    info=task.info
    return (info.priority if info else 3, (info.due_date if info and info.due_date else date.max), task.id)

@app.route('/tasks',methods=['GET','POST'])
@roles('admin','manager','operator')
@form_or_error
def tasks():
    from flask import g
    if request.method=='POST':
        task=task_from_form(request.form.get('kind',''),getint('product_id'),getint('source_id',False),getint('dest_id',False))
        g.db.commit()
        who=f' Pridelená: {task.assignee.username}.' if task.assigned_id else ' Zatiaľ nepridelená.'
        flash(f'Úloha #{task.id} vytvorená.'+who,'success');return redirect(url_for('tasks'))
    manager=g.user.role in tasking.MANAGERS
    view=request.args.get('view') or ('active' if manager else 'mine')
    active=g.db.scalars(select(Task).where(Task.status.in_(ACTIVE_TASKS))).all()
    if view=='closed':
        rows=g.db.scalars(select(Task).where(Task.status.not_in(ACTIVE_TASKS)).order_by(Task.completed_at.desc(),Task.id.desc()).limit(100)).all()
    else:
        # operators see their own work plus what they can take over
        rows=sorted((t for t in active if view=='active' or t.assigned_id in (g.user.id,None)),key=task_order)
    overview=None
    if manager:
        day=tasking.today()
        done=g.db.scalars(select(Task).where(Task.status=='done',Task.completed_at>=now()-timedelta(days=30))).all()
        times={}
        for t in done:
            minutes=tasking.duration_minutes(t,t.info)
            if minutes is not None:times.setdefault(t.assigned_id,[]).append(minutes)
        everybody=[x for t in times.values() for x in t]
        load=tasking.workload(g.db)
        overview={'open':sum(t.status=='open' for t in active),'assigned':sum(t.status=='assigned' for t in active),
                  'running':sum(t.status=='in_progress' for t in active),
                  'late':sum(bool(t.info and t.info.due_date and t.info.due_date<day) for t in active),
                  'average':round(sum(everybody)/len(everybody),1) if everybody else None,
                  'people':[{'user':u,'load':load.get(u.id,0),'done':sum(t.assigned_id==u.id for t in done),
                             'average':round(sum(times[u.id])/len(times[u.id]),1) if u.id in times else None} for u in workers()]}
    ps=g.db.execute(select(Product).where(Product.active==True).order_by(Product.name)).scalars().all()
    ls=g.db.execute(select(Location).order_by(Location.code)).scalars().all()
    return render_template('tasks.html',tasks=rows,view=view,overview=overview,products=ps,locations=ls,workers=workers())

@app.get('/tasks/<int:tid>')
@roles('admin','manager','operator')
def task_detail(tid):
    from flask import g
    task=g.db.get(Task,tid)
    if not task:abort(404)
    info=g.db.get(TaskInfo,tid)
    events=g.db.scalars(select(TaskEvent).where(TaskEvent.task_id==tid).order_by(TaskEvent.id)).all()
    minutes=tasking.duration_minutes(task,info)
    return render_template('task_detail.html',t=task,info=info,events=events,pallet=g.db.get(TaskPallet,tid),
                           active=task.status in ACTIVE_TASKS,mine=tasking.may_work(task,g.user),
                           missing=tasking.missing_scans(task,info),minutes=round(minutes,1) if minutes is not None else None,workers=workers())

def task_action(tid,action,message):
    from flask import g
    task=locked_task(tid)
    action(task)
    g.db.commit();flash(message,'success')
    return redirect(url_for('task_detail',tid=tid))

@app.post('/tasks/<int:tid>/take')
@roles('admin','manager','operator')
@form_or_error
def take_task(tid):
    from flask import g
    return task_action(tid,lambda t:tasking.take(g.db,t,g.user),'Úloha je tvoja.')

@app.post('/tasks/<int:tid>/start')
@roles('admin','manager','operator')
@form_or_error
def start_task(tid):
    from flask import g
    return task_action(tid,lambda t:tasking.start(g.db,t,g.user),'Úloha začatá.')

@app.post('/tasks/<int:tid>/confirm')
@roles('admin','manager','operator')
@form_or_error
def confirm_task(tid):
    from flask import g
    return task_action(tid,lambda t:tasking.confirm(g.db,t,g.user,request.form.get('which',''),request.form.get('code','')),'Pozícia potvrdená.')

@app.post('/tasks/<int:tid>/complete')
@roles('admin','manager','operator')
@form_or_error
def complete_task(tid):
    from flask import g
    return task_action(tid,lambda t:tasking.complete(g.db,t,g.user),'Úloha vykonaná a zaúčtovaná.')

@app.post('/tasks/<int:tid>/cancel')
@roles('admin','manager')
@form_or_error
def cancel_task(tid):
    from flask import g
    return task_action(tid,lambda t:tasking.cancel(g.db,t,g.user),'Úloha zrušená, rezervácia uvoľnená.')

@app.post('/tasks/<int:tid>/plan')
@roles('admin','manager')
@form_or_error
def plan_task(tid):
    from flask import g
    def apply(task):
        if task.status not in ACTIVE_TASKS:raise StockError('Úloha je už uzavretá.')
        info=tasking.info_for(g.db,task)
        info.priority=tasking.parse_priority(request.form.get('priority'))
        info.due_date=tasking.parse_due(request.form.get('due_date'))
        tasking.log(g.db,task,g.user.id,'plan',f'priorita {tasking.PRIORITIES[info.priority]}, termín {info.due_date or "bez termínu"}')
        choice=request.form.get('assignee','')
        if choice=='auto':
            if not tasking.auto_assign(g.db,task,g.user.id):raise StockError('Nie je žiadny aktívny skladník.')
        else:
            user=g.db.get(User,int(choice)) if choice.isdigit() else None
            if (user.id if user else None)!=task.assigned_id:tasking.assign(g.db,task,user,g.user.id)
    return task_action(tid,apply,'Úloha upravená.')

@app.post('/tasks/distribute')
@roles('admin','manager')
@form_or_error
def distribute_tasks():
    from flask import g
    queue=g.db.scalars(select(Task).where(Task.status=='open',Task.assigned_id.is_(None)).with_for_update()).all()
    count=0
    for task in sorted(queue,key=task_order):
        if tasking.auto_assign(g.db,task,g.user.id):count+=1
    if queue and not count:raise StockError('Nie je žiadny aktívny skladník.')
    g.db.commit();flash(f'Pridelené úlohy: {count}.','success')
    return redirect(url_for('tasks'))

@app.get('/stock')
@login_required
def stock():
    from flask import g
    rows=g.db.execute(select(Stock).where(Stock.qty>0).order_by(Stock.product_id,Stock.location_id)).scalars().all()
    return render_template('stock.html',stocks=rows)

@app.get('/mobile')
@login_required
def mobile():
    return render_template('mobile.html')

@app.get('/lookup')
@login_required
def lookup():
    from flask import g
    q=request.args.get('q','').strip()[:120]
    if not q:return redirect(url_for('mobile'))
    product=g.db.scalar(select(Product).where((Product.sku==q)|(Product.barcode==q)))
    locs=[]
    if not product:
        if q.startswith('LOC:') and q[4:].isdigit():
            found=g.db.get(Location,int(q[4:]));locs=[found] if found else []
        else:
            locs=g.db.scalars(select(Location).where(Location.code==q)).all()
    stocks=[]
    if product:stocks=g.db.execute(select(Stock).where(Stock.product_id==product.id,Stock.qty>0)).scalars().all()
    elif locs:stocks=g.db.execute(select(Stock).where(Stock.location_id.in_([l.id for l in locs]),Stock.qty>0)).scalars().all()
    return render_template('lookup.html',q=q,product=product,locs=locs,stocks=stocks)

@app.get('/label/<kind>/<int:oid>')
@login_required
def label(kind,oid):
    from flask import g
    if kind=='product':ob=g.db.get(Product,oid);value=ob.sku if ob else None
    elif kind=='location':ob=g.db.get(Location,oid);value=f'LOC:{ob.id}' if ob else None
    else:abort(404)
    if not value:abort(404)
    img=qrcode.make(value,image_factory=qrcode.image.svg.SvgPathImage,box_size=10,border=2)
    output=io.BytesIO();img.save(output)
    return Response(output.getvalue(),mimetype='image/svg+xml',headers={'Content-Disposition':f'inline; filename="{kind}_{oid}.svg"','Cache-Control':'private, no-store'})

FLOOR_COLORS={0:('#ffffff','#121212','Biela'),1:('#ffe15a','#121212','Žltá'),2:('#e34a4a','#ffffff','Červená'),3:('#39a66d','#ffffff','Zelená'),4:('#347bdb','#ffffff','Modrá'),5:('#ee8bc9','#121212','Ružová')}

def location_floor(db, loc_id):
    return recorded_floor(db,loc_id)

def barcode_svg(value):
    drawing=createBarcodeDrawing('Code128',value=value,barHeight=38,barWidth=1.15,humanReadable=False)
    return renderSVG.drawToString(drawing).encode('utf-8')

@app.get('/locations/<int:lid>/barcode.svg')
@login_required
def location_barcode(lid):
    from flask import g
    if not g.db.get(Location,lid):abort(404)
    svg=barcode_svg(f'LOC:{lid}')
    return Response(svg,mimetype='image/svg+xml',headers={'Cache-Control':'private, no-store'})

@app.get('/locations/<int:lid>/label')
@login_required
def location_print_label(lid):
    from flask import g
    loc=g.db.get(Location,lid)
    if not loc:abort(404)
    level=location_floor(g.db,lid)
    bg,fg,cname=FLOOR_COLORS.get(level,('#d1d5db','#121212','Sivá'))
    svg=barcode_svg(f'LOC:{lid}')
    barcode_uri='data:image/svg+xml;base64,'+base64.b64encode(svg).decode('ascii')
    return render_template('location_label.html',loc=loc,level=level,bg=bg,fg=fg,color_name=cname,barcode_uri=barcode_uri,barcode_value=f'LOC:{lid}',dims=g.db.get(LocationDimensions,lid))

@app.route('/users',methods=['GET','POST'])
@roles('admin')
@form_or_error
def users():
    from flask import g
    if request.method=='POST':
        username=request.form.get('username','').strip();pw=request.form.get('password','');role=request.form.get('role','operator')
        if not username or len(username)>80 or len(pw)<12 or role not in ('admin','manager','operator','viewer'):raise StockError('Používateľ: meno, heslo min. 12 znakov a platná rola.')
        g.db.add(User(username=username,password_hash=generate_password_hash(pw),role=role))
        g.db.commit();flash('Používateľ vytvorený.','success');return redirect(url_for('users'))
    return render_template('users.html',users=g.db.execute(select(User).order_by(User.username)).scalars().all())

@app.post('/users/<int:uid>')
@roles('admin')
@form_or_error
def update_user(uid):
    from flask import g
    user=g.db.get(User,uid)
    if user is None:abort(404)
    role=request.form.get('role','');active='active' in request.form;pw=request.form.get('password','')
    if role not in ('admin','manager','operator','viewer'):raise StockError('Neplatná rola.')
    if pw and len(pw)<12:raise StockError('Heslo musí mať minimálne 12 znakov.')
    # The acting admin stays an active admin, so at least one always exists.
    if user.id==g.user.id and (role!='admin' or not active):raise StockError('Vlastný účet nemôžeš deaktivovať ani mu odobrať rolu správcu.')
    user.role=role;user.active=active
    if not active or role=='viewer':tasking.release_user_tasks(g.db,user.id,g.user.id)
    if pw:
        user.password_hash=generate_password_hash(pw)
        g.db.execute(delete(LoginAttempt).where(LoginAttempt.username==user.username.lower()))
        if user.id==g.user.id:session['pv']=password_version(user)
    g.db.add(Audit(user_id=g.user.id,action='user.edit',detail=f'id={uid};role={role};active={active};heslo={"zmenené" if pw else "bez zmeny"}'))
    g.db.commit();flash('Účet upravený.','success');return redirect(url_for('users'))

@app.get('/audit')
@roles('admin','manager')
def audit():
    from flask import g
    rows=g.db.execute(select(Audit).order_by(Audit.id.desc()).limit(200)).scalars().all()
    return render_template('audit.html',audit=rows)

@app.get('/export/stock.csv')
@login_required
def export_stock():
    from flask import g
    import csv
    s=io.StringIO();w=csv.writer(s,delimiter=';');w.writerow(['SKU','Produkt','Jednotka','Sklad','Pozícia','Šarža','Množstvo','Rezervované'])
    for r in g.db.execute(select(Stock).where(Stock.qty>0)).scalars():
        w.writerow([r.product.sku,r.product.name,r.product.unit,r.location.warehouse.code,r.location.code,r.lot,str(r.qty),str(r.reserved)])
    return Response('\ufeff'+s.getvalue(),mimetype='text/csv; charset=utf-8',headers={'Content-Disposition':'attachment; filename="smartwms_zasoby.csv"'})

@app.errorhandler(403)
def err403(e):return render_template('error.html',message='Na túto operáciu nemáš oprávnenie.'),403
@app.errorhandler(404)
def err404(e):return render_template('error.html',message='Stránka sa nenašla.'),404
@app.errorhandler(400)
def err400(e):return render_template('error.html',message='Neplatná požiadavka alebo bezpečnostný token.'),400

if __name__=='__main__':
    app.run(debug=os.getenv('APP_ENV')!='production',port=int(os.getenv('PORT','8080')))
