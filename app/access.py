import secrets, os
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, Request
from .db import *
from .localization import error, label

def fail(message="Not authorized.",status=403): raise HTTPException(status,error(message))
def require(condition,message="Not authorized.",status=403):
    if not condition: fail(message,status)

def auth(request: Request):
    token=request.cookies.get("rs_session","")
    with db() as c:
        row=one(c,"SELECT u.id,u.name,u.email,u.verified,u.internal_agent,s.csrf,s.expires FROM sessions s JOIN users u ON u.id=s.user_id WHERE token_hash=? AND u.active=1",(get_hash(token),))
        require(row and row["expires"]>now(),"Sign in to continue.",401)
        if request.method not in ("GET","HEAD","OPTIONS"):
            require(secrets.compare_digest(row["csrf"],request.headers.get("X-CSRF-Token","")),"Invalid request token.")
        row["roles"]=[r["role"] for r in all_rows(c,"SELECT role FROM user_roles WHERE user_id=?",(row["id"],))]
        return row

def role(u,*roles): return bool(set(u["roles"]) & set(roles))
def admin(u): return role(u,"admin")
def user_has(c, uid, wanted):
    return bool(one(c,"SELECT 1 FROM user_roles r JOIN users u ON u.id=r.user_id WHERE r.user_id=? AND r.role=? AND u.active=1",(uid,wanted)))
def must(c, table, id):
    row=one(c,f"SELECT * FROM {table} WHERE id=?",(id,))
    require(row,"Record not found.",404)
    return row

def unit(c,uid):
    r=one(c,"SELECT x.*,p.owner_id,p.title,p.city,p.district,p.address,p.description,p.kind,p.verified,p.ownership_ref FROM units x JOIN properties p ON p.id=x.property_id WHERE x.id=?",(uid,))
    require(r,"Unit not found.",404)
    return r

def assigned(c,u,unit_id,kind=None,collect=False):
    sql="SELECT * FROM assignments WHERE unit_id=? AND agent_id=? AND accepted=1 AND starts<=? AND (ends IS NULL OR ends>?)"
    vals=[unit_id,u["id"],today(),today()]
    if kind: sql+=" AND kind=?"; vals.append(kind)
    if collect: sql+=" AND collection=1 AND kind='manager'"
    return one(c,sql,vals) if role(u,"agent") else None

def can_unit(c,u,x,kind=None):
    return admin(u) or x["owner_id"]==u["id"] or bool(assigned(c,u,x["id"],kind))
def can_contract(c,u,k,kind=None):
    return admin(u) or u["id"] in (k["owner_id"],k["renter_id"]) or bool(assigned(c,u,k["unit_id"],kind))
def can_manage(c,u,k,kind="manager"):
    return admin(u) or u["id"]==k["owner_id"] or bool(assigned(c,u,k["unit_id"],kind))
def can_collect(c,u,k):
    return admin(u) or u["id"]==k["owner_id"] or bool(assigned(c,u,k["unit_id"],collect=True))
def contract(c,u,kid):
    k=must(c,"contracts",kid); require(can_contract(c,u,k)); return k
def current_assignment(c,unit_id,kind,at=None):
    at=at or today()
    return one(c,"SELECT * FROM assignments WHERE unit_id=? AND kind=? AND accepted=1 AND starts<=? AND (ends IS NULL OR ends>?) ORDER BY starts DESC,id DESC LIMIT 1",(unit_id,kind,at,at))

def txt(data,key,default="",required=False,limit=4000):
    value=data.get(key,default)
    require(isinstance(value,str),f"{key} must be text.",422)
    value=value.strip()
    require(len(value)<=limit and (value or not required),f"Invalid {key}.",422)
    return value

def integer(data,key,default=0,minval=0,maxval=1000000000):
    value=data.get(key,default)
    try:
        require(not isinstance(value,bool) and str(value).isdigit(),f"Invalid {key}.",422)
        value=int(value)
    except (TypeError,ValueError): fail(f"Invalid {key}.",422)
    require(minval<=value<=maxval,f"Invalid {key}.",422)
    return value

def choice(data,key,choices,default=None):
    v=data.get(key,default); require(v in choices,f"Invalid {key}.",422); return v

def iso(data,key,default=None):
    v=txt(data,key,default or "",True,10)
    try: return date.fromisoformat(v).isoformat()
    except ValueError: fail(f"Invalid date: {key}.",422)

def monetary(data,key,default=0):
    try: return money(data.get(key,default))
    except ValueError as e: fail(str(e),422)

def percentage(data,key,default=0):
    try: return percent(data.get(key,default))
    except ValueError as e: fail(str(e),422)
