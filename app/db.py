import os, sqlite3, secrets, hashlib, hmac
from contextlib import contextmanager
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DB_PATH", "data/realstate.db"))
PRODUCTION = os.getenv("APP_ENV", "development") == "production"
ROLES = {"owner", "renter", "agent", "admin"}

def today(): return date.today().isoformat()
def now(): return datetime.now(timezone.utc).isoformat()
def get_hash(value): return hashlib.sha256(value.encode()).hexdigest()

@contextmanager
def db(write=False):
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=15000")
    try:
        if write: c.execute("BEGIN IMMEDIATE")
        yield c
        if write: c.commit()
    except BaseException:
        if write: c.rollback()
        raise
    finally: c.close()

def one(c, sql, params=()):
    row=c.execute(sql,params).fetchone()
    return dict(row) if row else None

def all_rows(c, sql, params=()):
    return [dict(r) for r in c.execute(sql,params)]

def insert(c, table, **fields):
    # Table and field names are only passed as constants by server code.
    return c.execute(f"INSERT INTO {table} ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})",tuple(fields.values())).lastrowid

def audit(c, actor, action, entity, entity_id=None, details=""):
    insert(c,"audit",actor_id=actor,action=action,entity=entity,entity_id=entity_id,details=details)

def notice(c, uid, message):
    if uid: insert(c,"notices",user_id=uid,message=message)

def money(value):
    try:
        d=Decimal(str(value))
        if not d.is_finite() or d<0 or d>Decimal("1000000000000") or d!=d.quantize(Decimal(".01")): raise ValueError()
        return int(d*100)
    except (ValueError, InvalidOperation, TypeError): raise ValueError("Enter a non-negative monetary amount with at most two decimal places.")

def percent(value):
    v=money(value)
    if v>10000: raise ValueError("Percentage must be between 0 and 100.")
    return v

def fee(amount, value, mode):
    return value if mode=="fixed" else int((Decimal(amount)*value/10000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

def hash_password(password):
    salt=secrets.token_hex(16)
    return salt+":"+hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex()

def check_password(password, stored):
    try:
        salt, value=stored.split(":")
        calculated=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex()
        return hmac.compare_digest(value,calculated)
    except (ValueError, TypeError): return False

def create_user(c,name,email,password,roles,verified=0,internal_agent=0):
    uid=insert(c,"users",name=name,email=email.lower(),password=hash_password(password),verified=verified,internal_agent=internal_agent)
    for role in roles: insert(c,"user_roles",user_id=uid,role=role)
    return uid

def init_db():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript((ROOT/"schema.sql").read_text())
    with db(True) as c:
        if one(c,"SELECT id FROM users LIMIT 1"):
            if PRODUCTION and one(c,"SELECT id FROM legal_templates WHERE demo=1 LIMIT 1"):
                raise RuntimeError("Demo database cannot be used in production. Provision a clean database.")
            return
        if PRODUCTION:
            email=os.getenv("ADMIN_EMAIL","")
            password=os.getenv("ADMIN_PASSWORD","")
            if not email or len(password)<16: raise RuntimeError("Production requires ADMIN_EMAIL and ADMIN_PASSWORD (16+ characters).")
            create_user(c,"Administrator",email,password,["admin"],1)
            return
        accounts={}
        demo_password=os.getenv("DEMO_PASSWORD") or secrets.token_urlsafe(24)
        if len(demo_password)<12: raise RuntimeError("DEMO_PASSWORD must contain at least 12 characters.")
        if not os.getenv("DEMO_PASSWORD"):
            print("LOCAL DEVELOPMENT ONLY — generated demo account password:",demo_password,flush=True)
        for role,name in [("admin","Administrator"),("owner","Sara Hassan"),("renter","Dilan Ali"),("agent","Aram Karim")]:
            accounts[role]=create_user(c,name,role+"@demo.test",demo_password,[role],1)
        manager=create_user(c,"System Property Services","system@demo.test",demo_password,["agent"],1,1)
        create_user(c,"Second renter","renter2@demo.test",demo_password,["renter"],1)
        for lang,body in [
          ("en","DEVELOPMENT SAMPLE — not legally approved. Parties agree to the separately displayed terms. Obtain local legal review and required authentication."),
          ("ku","نموونەی تاقیکردنەوە — پەسەندکراوی یاسایی نییە. پێویستە پێداچوونەوەی یاسایی بکرێت."),
          ("ar","نموذج تجريبي غير معتمد قانونياً. يجب الحصول على المراجعة القانونية والمصادقة المطلوبة.")]:
            insert(c,"legal_templates",title="Development rental agreement",version="demo-1",language=lang,body=body,effective="2020-01-01",reviewer="Development only",approval_ref="DEMO",approved=1,demo=1)
        for title,city,district,kind,rent,rooms,size in [
            ("Park View Apartment","Sulaymaniyah","Bakhtiary","Apartment",850000,3,120),
            ("Bright family villa","Sulaymaniyah","Raparin","Villa",1500000,5,260),
            ("Central business office","Erbil","Ankawa","Office",1200000,2,90),
            ("Quiet garden home","Sulaymaniyah","Goizha","House",650000,3,140)]:
            p=insert(c,"properties",owner_id=accounts["owner"],title=title,kind=kind,city=city,district=district,description="Development sample rental listing.",verified=1,ownership_ref="DEMO")
            u=insert(c,"units",property_id=p,name="Unit 1",rooms=rooms,size=size,rent=rent*100,deposit=rent*100,currency="IQD",facilities="Parking, water, electricity",status="Available")
            if title.startswith("Park"):
                insert(c,"assignments",unit_id=u,agent_id=accounts["agent"],kind="broker",starts=today(),owner_fee=25000000,renter_fee=25000000,accepted=1,scope="Demo brokerage")
                insert(c,"assignments",unit_id=u,agent_id=manager,kind="manager",starts=today(),collection=1,fee_value=500,accepted=1,scope="Demo management")
        # A clearly labeled demonstration lease makes the renter dashboard usable immediately.
        demo_unit=one(c,"SELECT x.* FROM units x JOIN properties p ON p.id=x.property_id WHERE p.title='Quiet garden home'")
        template=one(c,"SELECT * FROM legal_templates WHERE language='en'")
        kid=insert(c,"contracts",unit_id=demo_unit["id"],owner_id=accounts["owner"],renter_id=accounts["renter"],template_id=template["id"],template_snapshot=template["body"],starts=today(),ends=(date.today()+timedelta(days=365)).isoformat(),rent=demo_unit["rent"],deposit=0,currency="IQD",due_day=5,terms="Development sample. No legal effect.",maintenance_payer="owner",status="Active",owner_approved=1,renter_approved=1,signature_ref="DEMO",legal_ref="DEMO",reviewed=1)
        insert(c,"deposits",contract_id=kid,holder_id=accounts["owner"],required=0)
        c.execute("UPDATE units SET status='Rented' WHERE id=?",(demo_unit["id"],))
        for category,amount in [("Electricity",75000),("Water",25000),("Security",30000)]:
            insert(c,"services",contract_id=kid,category=category,method="fixed",amount=amount*100,payer="renter",recipient_id=accounts["owner"])
        audit(c,None,"seed","database")
