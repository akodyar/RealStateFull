import os, secrets, hashlib, hmac
from contextlib import contextmanager
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

ROOT = Path(__file__).resolve().parent
DATABASE_URL = os.getenv("DATABASE_URL", "")
PRODUCTION = os.getenv("APP_ENV", "development") == "production"
ROLES = {"owner", "renter", "agent", "admin"}

def today(): return date.today().isoformat()
def now(): return datetime.now(timezone.utc).isoformat()
def get_hash(value): return hashlib.sha256(value.encode()).hexdigest()

class DatabaseConstraintError(Exception):
    """A uniqueness, reference or check constraint was violated."""

class Connection:
    def __init__(self, raw):
        self.raw = raw

    def execute(self, query, params=()):
        from psycopg import IntegrityError
        try:
            # All placeholders are internal, parameterized SQL; literal % must be escaped.
            if params:
                return self.raw.execute(query.replace("%", "%%").replace("?", "%s"), tuple(params))
            return self.raw.execute(query)
        except IntegrityError as exc:
            raise DatabaseConstraintError() from exc

    def executescript(self, script):
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)

def connect():
    if not DATABASE_URL and not os.getenv("PGHOST"):
        raise RuntimeError("Set DATABASE_URL or PostgreSQL PGHOST/PGDATABASE/PGUSER/PGPASSWORD.")
    from psycopg import connect as pg_connect
    from psycopg.rows import dict_row
    return Connection(pg_connect(DATABASE_URL, row_factory=dict_row, connect_timeout=10))

@contextmanager
def db(write=False):
    c = connect()
    try:
        # Reproduce the previous serialized write semantics across API processes.
        # PostgreSQL releases this transaction lock automatically on commit/rollback.
        if write:
            c.execute("SELECT pg_advisory_xact_lock(7851432026)")
        yield c
        c.raw.commit()
    except BaseException:
        c.raw.rollback()
        raise
    finally:
        c.raw.close()

def normalize_row(row):
    # SUM(bigint) in PostgreSQL is NUMERIC. These columns are all integral.
    return {k: int(v) if isinstance(v, Decimal) and v == v.to_integral_value() else v
            for k, v in dict(row).items()}

def one(c, sql, params=()):
    row=c.execute(sql,params).fetchone()
    return normalize_row(row) if row else None

def all_rows(c, sql, params=()):
    return [normalize_row(r) for r in c.execute(sql,params)]

NO_ID = {"sessions", "user_roles", "favorites", "deposits", "allocations", "contract_fee_rules", "management_bases", "schema_versions"}

def insert(c, table, **fields):
    # Table and field names are only passed as constants by server code.
    query = f"INSERT INTO {table} ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})"
    if table in NO_ID:
        c.execute(query, tuple(fields.values()))
        return None
    return c.execute(query + " RETURNING id", tuple(fields.values())).fetchone()["id"]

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
    with db(True) as c:
        c.executescript((ROOT/"schema.sql").read_text())
        if one(c,"SELECT id FROM users LIMIT 1"):
            if PRODUCTION and one(c,"SELECT id FROM legal_templates WHERE demo=1 LIMIT 1"):
                raise RuntimeError("Demo database cannot be used in production. Provision a clean database.")
            return
        if PRODUCTION:
            email=os.getenv("ADMIN_EMAIL","")
            password=os.getenv("ADMIN_PASSWORD","")
            if not email or len(password)<16: raise RuntimeError("Production requires ADMIN_EMAIL and ADMIN_PASSWORD (16+ characters).")
            create_user(c,"بەڕێوەبەر",email,password,["admin"],1)
            return
        accounts={}
        demo_password=os.getenv("DEMO_PASSWORD") or secrets.token_urlsafe(24)
        if len(demo_password)<12: raise RuntimeError("DEMO_PASSWORD must contain at least 12 characters.")
        if not os.getenv("DEMO_PASSWORD"):
            print("LOCAL DEVELOPMENT ONLY — generated demo account password:",demo_password,flush=True)
        for role,name in [("admin","بەڕێوەبەر"),("owner","سارا حەسەن"),("renter","دیلان عەلی"),("agent","ئارام کەریم")]:
            accounts[role]=create_user(c,name,role+"@demo.test",demo_password,[role],1)
        manager=create_user(c,"خزمەتگوزارییەکانی موڵکی سیستەم","system@demo.test",demo_password,["agent"],1,1)
        create_user(c,"کرێچی دووەم","renter2@demo.test",demo_password,["renter"],1)
        insert(c,"legal_templates",title="نموونەی گرێبەستی کرێ",version="demo-1",language="ku",body="نموونەی تاقیکردنەوە — پەسەندکراوی یاسایی نییە. پێویستە پێداچوونەوەی یاسایی بکرێت.",effective="2020-01-01",reviewer="تەنها بۆ تاقیکردنەوە",approval_ref="DEMO",approved=1,demo=1)
        for title,city,district,kind,rent,rooms,size in [
            ("شوقەی دیدەنی پارک","سلێمانی","بەختیاری","Apartment",850000,3,120),
            ("ڤێلای خێزانی","سلێمانی","ڕاپەڕین","Villa",1500000,5,260),
            ("نووسینگەی ناوەندی بازرگانی","هەولێر","عەنکاوە","Office",1200000,2,90),
            ("خانووی باخچەدار","سلێمانی","گۆیژە","House",650000,3,140)]:
            p=insert(c,"properties",owner_id=accounts["owner"],title=title,kind=kind,city=city,district=district,description="ئەم موڵکە نموونەیەکی تاقیکردنەوەیە.",verified=1,ownership_ref="DEMO")
            u=insert(c,"units",property_id=p,name="یەکەی ١",rooms=rooms,size=size,rent=rent*100,deposit=rent*100,currency="IQD",facilities="پارکینگ، ئاو، کارەبا",status="Available")
            if title=="شوقەی دیدەنی پارک":
                insert(c,"assignments",unit_id=u,agent_id=accounts["agent"],kind="broker",starts=today(),owner_fee=25000000,renter_fee=25000000,accepted=1,scope="ناوبژیوانی نموونە")
                insert(c,"assignments",unit_id=u,agent_id=manager,kind="manager",starts=today(),collection=1,fee_value=500,accepted=1,scope="بەڕێوەبردنی نموونە")
        # A clearly labeled demonstration lease makes the renter dashboard usable immediately.
        demo_unit=one(c,"SELECT x.* FROM units x JOIN properties p ON p.id=x.property_id WHERE p.title='خانووی باخچەدار'")
        template=one(c,"SELECT * FROM legal_templates WHERE language='ku'")
        kid=insert(c,"contracts",unit_id=demo_unit["id"],owner_id=accounts["owner"],renter_id=accounts["renter"],template_id=template["id"],template_snapshot=template["body"],starts=today(),ends=(date.today()+timedelta(days=365)).isoformat(),rent=demo_unit["rent"],deposit=0,currency="IQD",due_day=5,terms="نموونەی تاقیکردنەوە؛ هیچ کاریگەرییەکی یاسایی نییە.",maintenance_payer="owner",status="Active",owner_approved=1,renter_approved=1,signature_ref="DEMO",legal_ref="DEMO",reviewed=1)
        insert(c,"deposits",contract_id=kid,holder_id=accounts["owner"],required=0)
        c.execute("UPDATE units SET status='Rented' WHERE id=?",(demo_unit["id"],))
        for category,amount in [("Electricity",75000),("Water",25000),("Security",30000)]:
            insert(c,"services",contract_id=kid,category=category,method="fixed",amount=amount*100,payer="renter",recipient_id=accounts["owner"])
        audit(c,None,"seed","database")
