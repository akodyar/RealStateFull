import asyncio, re, json, csv, io, logging, time
from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime, timedelta
from fastapi import FastAPI, Request, Response, Depends, Body
from fastapi.exceptions import RequestValidationError
from .localization import error, label
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from .finance import *

log=logging.getLogger("realstate")
STATIC=ROOT/"static"

def _bill_current_month():
    with db(True) as c: bill_all(c,today()[:7])

async def billing_worker():
    while True:
        try:
            await asyncio.to_thread(_bill_current_month)
        except Exception: log.exception("Recurring billing cycle failed")
        await asyncio.sleep(3600)

@asynccontextmanager
async def lifespan(app):
    init_db()
    task=asyncio.create_task(billing_worker())
    yield
    task.cancel()

app=FastAPI(title="RealStateFull API",version="2.0.0",lifespan=lifespan,docs_url=None if PRODUCTION else "/docs",redoc_url=None,openapi_url=None if PRODUCTION else "/openapi.json")

@app.middleware("http")
async def security(request,call_next):
    response=await call_next(request)
    response.headers.update({"X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY","Referrer-Policy":"same-origin","Content-Security-Policy":"default-src 'self'; img-src 'self' https: data:; style-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'","Permissions-Policy":"geolocation=(), camera=(), microphone=()"})
    if request.url.path.startswith("/api/"): response.headers["Cache-Control"]="no-store"
    if PRODUCTION: response.headers["Strict-Transport-Security"]="max-age=31536000; includeSubDomains"
    return response

@app.exception_handler(DatabaseConstraintError)
async def integrity(request,exc): return JSONResponse({"detail":error("This conflicts with an existing record or violates a data constraint.")},409)

@app.exception_handler(RequestValidationError)
async def invalid_request(request,exc):
    return JSONResponse({"detail":"زانیارییە نێردراوەکان نادروستن؛ دووبارە بیانپشکنە."},422)

def session(c,uid,response):
    token=secrets.token_urlsafe(40); csrf=secrets.token_urlsafe(32)
    c.execute("DELETE FROM sessions WHERE expires<?",(now(),))
    insert(c,"sessions",token_hash=get_hash(token),user_id=uid,csrf=csrf,expires=(datetime.now(timezone.utc)+timedelta(hours=12)).isoformat())
    response.set_cookie("rs_session",token,max_age=43200,httponly=True,secure=PRODUCTION or os.getenv("SECURE_COOKIES")=="1",samesite="strict",path="/")
    return {"ok":True,"csrf":csrf}

attempts={}
def throttle(request, key):
    ip=request.client.host if request.client else "unknown"
    bucket=(ip,key); t=time.monotonic()
    if len(attempts)>5000: attempts.clear()
    vals=[v for v in attempts.get(bucket,[]) if t-v<60]
    require(len(vals)<12,"Too many attempts. Try again in one minute.",429)
    attempts[bucket]=vals+[t]

@app.post("/api/login")
def login(request:Request,response:Response,data:dict=Body(...)):
    throttle(request,"login")
    email=txt(data,"email",required=True,limit=254).lower(); pw=txt(data,"password",required=True,limit=256)
    with db(True) as c:
        row=one(c,"SELECT * FROM users WHERE email=? AND active=1",(email,))
        require(row and check_password(pw,row["password"]),"Invalid email or password.",401)
        audit(c,row["id"],"login","user",row["id"]); return session(c,row["id"],response)

@app.post("/api/register")
def register(request:Request,response:Response,data:dict=Body(...)):
    throttle(request,"register")
    email=txt(data,"email",required=True,limit=254).lower(); pw=txt(data,"password",required=True,limit=256)
    require(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) and len(pw)>=12,"Valid email and password of 12+ characters required.",422)
    r=choice(data,"role",{"owner","renter","agent"})
    with db(True) as c:
        uid=create_user(c,txt(data,"name",required=True,limit=100),email,pw,[r])
        audit(c,uid,"register","user",uid); return session(c,uid,response)

@app.get("/api/me")
def me(u=Depends(auth)): return {k:v for k,v in u.items() if k!="expires"}

@app.post("/api/logout")
def logout(request:Request,response:Response,u=Depends(auth)):
    with db(True) as c: c.execute("DELETE FROM sessions WHERE token_hash=?",(get_hash(request.cookies["rs_session"]),))
    response.delete_cookie("rs_session"); return {"ok":True}

@app.get("/api/listings")
def listings(search:str="",kind:str="",city:str="",max_rent:str="",rooms:int=0,min_size:int=0,currency:str=""):
    sql="""SELECT x.id,x.name,x.rooms,x.size,x.rent,x.deposit,x.currency,x.facilities,x.image_url,x.latitude,x.longitude,p.title,p.city,p.district,p.description,p.kind
        FROM units x JOIN properties p ON p.id=x.property_id WHERE x.status='Available' AND p.verified=1"""
    params=[]
    if search: sql+=" AND (p.title ILIKE ? OR p.city ILIKE ? OR p.district ILIKE ?)"; params += [f"%{search[:100]}%"]*3
    if city: sql+=" AND p.city=?"; params.append(city)
    if kind: sql+=" AND p.kind=?"; params.append(kind)
    if currency: sql+=" AND x.currency=?"; params.append(currency)
    if max_rent:
        try: val=money(max_rent)
        except ValueError as e: fail(str(e),422)
        sql+=" AND x.rent<=?"; params.append(val)
    if rooms: sql+=" AND x.rooms>=?"; params.append(rooms)
    if min_size: sql+=" AND x.size>=?"; params.append(min_size)
    with db() as c: return all_rows(c,sql+" ORDER BY x.id DESC LIMIT 200",params)

@app.get("/api/units")
def units(u=Depends(auth)):
    with db() as c:
        rows=all_rows(c,"SELECT x.id FROM units x ORDER BY x.id DESC")
        return [x for row in rows if can_unit(c,u,x:=unit(c,row["id"]))]
@app.post("/api/properties")
def create_property(data:dict,u=Depends(auth)):
    require(role(u,"owner","admin"))
    with db(True) as c:
        owner=integer(data,"owner_id",u["id"],1) if admin(u) else u["id"]
        require(user_has(c,owner,"owner"),"Select an owner.",422)
        pid=insert(c,"properties",owner_id=owner,title=txt(data,"title",required=True,limit=120),kind=choice(data,"kind",{"House","Apartment","Villa","Office","Shop","Commercial","Warehouse"}),city=txt(data,"city",required=True,limit=80),district=txt(data,"district",limit=100),address=txt(data,"address",limit=300),description=txt(data,"description"),ownership_ref=txt(data,"ownership_ref",required=True,limit=200))
        audit(c,u["id"],"create","property",pid); return {"id":pid}

@app.get("/api/properties")
def properties(u=Depends(auth)):
    with db() as c: return all_rows(c,"SELECT * FROM properties ORDER BY id DESC") if admin(u) else all_rows(c,"SELECT * FROM properties WHERE owner_id=? ORDER BY id DESC",(u["id"],))

@app.post("/api/properties/{pid}/units")
def create_unit(pid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        p=must(c,"properties",pid); require(admin(u) or p["owner_id"]==u["id"])
        rent=monetary(data,"rent"); require(rent>0,"Rent must be positive.",422)
        image=txt(data,"image_url",limit=500); require(not image or image.startswith("https://"),"Use an HTTPS image address.",422)
        uid=insert(c,"units",property_id=pid,name=txt(data,"name",required=True,limit=100),rooms=integer(data,"rooms",0,0,1000),size=integer(data,"size",0,0,1000000),rent=rent,deposit=monetary(data,"deposit"),currency=choice(data,"currency",{"IQD","USD"},"IQD"),facilities=txt(data,"facilities",limit=500),image_url=image,latitude=txt(data,"latitude",limit=30),longitude=txt(data,"longitude",limit=30))
        audit(c,u["id"],"create","unit",uid); return {"id":uid}

@app.post("/api/properties/{pid}/verify")
def verify_property(pid:int,data:dict,u=Depends(auth)):
    require(admin(u))
    with db(True) as c:
        p=must(c,"properties",pid); evidence=txt(data,"evidence",required=True,limit=1000)
        require(p["ownership_ref"],"Ownership record required.",422)
        c.execute("UPDATE properties SET verified=1 WHERE id=?",(pid,))
        audit(c,u["id"],"verify","property",pid,evidence); notice(c,p["owner_id"],"خاوەندارێتی موڵک پشتڕاست کرایەوە."); return {"ok":True}

@app.post("/api/units/{uid}/status")
def set_status(uid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        x=unit(c,uid); require(can_unit(c,u,x,"broker"))
        status=choice(data,"status",{"Available","Unavailable","Archived","Under Maintenance","Draft"})
        require(not one(c,"SELECT id FROM contracts WHERE unit_id=? AND status='Active'",(uid,)),"Active contract prevents status change.",409)
        require(status!="Available" or x["verified"],"Ownership verification required before publishing.",409)
        c.execute("UPDATE units SET status=? WHERE id=?",(status,uid));audit(c,u["id"],status,"unit",uid);return {"ok":True}

@app.get("/api/agents")
def agents(u=Depends(auth)):
    with db() as c: return all_rows(c,"SELECT u.id,u.name,u.internal_agent FROM users u JOIN user_roles r ON r.user_id=u.id WHERE r.role='agent' AND u.verified=1 AND u.active=1 ORDER BY u.name")

@app.get("/api/assignments")
def assignments(u=Depends(auth)):
    with db() as c:
        rows=all_rows(c,"SELECT a.*,u.name agent_name FROM assignments a JOIN users u ON u.id=a.agent_id ORDER BY a.id DESC")
        return [a for a in rows if admin(u) or a["agent_id"]==u["id"] or unit(c,a["unit_id"])["owner_id"]==u["id"]]

@app.post("/api/units/{uid}/assign")
def assign(uid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        x=unit(c,uid);require(admin(u) or x["owner_id"]==u["id"])
        agent_id=integer(data,"agent_id",minval=1);a=must(c,"users",agent_id)
        require(user_has(c,agent_id,"agent") and a["verified"],"Select a verified agent.",422)
        kind=choice(data,"kind",{"broker","manager"}); starts=iso(data,"starts",today());require(starts>=today(),"Assignment cannot be backdated.",422)
        basis=choice(data,"fee_basis",{"collected","contractual","fixed"},"collected")
        mode=choice(data,"fee_mode",{"fixed","percent"},"fixed")
        id=insert(c,"assignments",unit_id=uid,agent_id=agent_id,kind=kind,starts=starts,collection=1 if data.get("collection") is True and kind=="manager" else 0,fee_basis=basis,fee_value=monetary(data,"fee_value") if basis=="fixed" else percentage(data,"fee_value"),owner_fee=monetary(data,"owner_fee") if mode=="fixed" else percentage(data,"owner_fee"),renter_fee=monetary(data,"renter_fee") if mode=="fixed" else percentage(data,"renter_fee"),fee_mode=mode,scope=txt(data,"scope",required=True,limit=1000))
        notice(c,agent_id,f"ئەرکی نوێی {label(kind)} ژمارە {id} چاوەڕوانی قبوڵکردنتە.");audit(c,u["id"],"propose","assignment",id);return {"id":id}

@app.post("/api/assignments/{aid}/accept")
def accept_assignment(aid:int,u=Depends(auth)):
    with db(True) as c:
        a=must(c,"assignments",aid);require(a["agent_id"]==u["id"]);require(not a["accepted"],"Already accepted.",409)
        require(a["starts"]>=today(),"Ask the owner to reissue the expired assignment.",409)
        require(not one(c,"SELECT id FROM assignments WHERE unit_id=? AND kind=? AND accepted=1 AND starts>? AND (ends IS NULL OR ends>?)",(a["unit_id"],a["kind"],a["starts"],a["starts"])),"Later assignment exists.",409)
        c.execute("UPDATE assignments SET ends=? WHERE unit_id=? AND kind=? AND accepted=1 AND (ends IS NULL OR ends>?)",(a["starts"],a["unit_id"],a["kind"],a["starts"]))
        c.execute("UPDATE assignments SET accepted=1 WHERE id=?",(aid,))
        audit(c,u["id"],"accept","assignment",aid);return {"ok":True}

@app.post("/api/assignments/{aid}/end")
def end_assignment(aid:int,u=Depends(auth)):
    with db(True) as c:
        a=must(c,"assignments",aid);require(admin(u) or unit(c,a["unit_id"])["owner_id"]==u["id"])
        c.execute("UPDATE assignments SET ends=? WHERE id=? AND (ends IS NULL OR ends>?)",(today(),aid,today()));audit(c,u["id"],"end","assignment",aid);return {"ok":True}

@app.get("/api/favorites")
def favorites(u=Depends(auth)):
    with db() as c: return [r["unit_id"] for r in all_rows(c,"SELECT unit_id FROM favorites WHERE user_id=?",(u["id"],))]
@app.post("/api/units/{uid}/favorite")
def favorite(uid:int,u=Depends(auth)):
    with db(True) as c:
        x=unit(c,uid);require(x["verified"] and x["status"]=="Available","Not available.",409)
        exists=one(c,"SELECT 1 FROM favorites WHERE unit_id=? AND user_id=?",(uid,u["id"]))
        if exists: c.execute("DELETE FROM favorites WHERE unit_id=? AND user_id=?",(uid,u["id"]))
        else: insert(c,"favorites",unit_id=uid,user_id=u["id"])
        return {"saved":not bool(exists)}

@app.get("/api/applications")
def applications(u=Depends(auth)):
    with db() as c:
        return [a for a in all_rows(c,"SELECT a.*,u.name renter_name,p.title FROM applications a JOIN users u ON u.id=a.renter_id JOIN units x ON x.id=a.unit_id JOIN properties p ON p.id=x.property_id ORDER BY a.id DESC") if a["renter_id"]==u["id"] or can_unit(c,u,unit(c,a["unit_id"]),"broker")]
@app.post("/api/units/{uid}/apply")
def apply(uid:int,data:dict,u=Depends(auth)):
    require(role(u,"renter"))
    with db(True) as c:
        x=unit(c,uid);require(x["status"]=="Available" and x["verified"] and x["owner_id"]!=u["id"],"Unit is not available.",409)
        kind=choice(data,"kind",{"application","viewing"},"application")
        require(not one(c,"SELECT id FROM applications WHERE unit_id=? AND renter_id=? AND kind=? AND status IN ('Submitted','Approved')",(uid,u["id"],kind)),"Existing request already submitted.",409)
        aid=insert(c,"applications",unit_id=uid,renter_id=u["id"],kind=kind,message=txt(data,"message",limit=2000),appointment=txt(data,"appointment",limit=60))
        notice(c,x["owner_id"],f"{label(kind)}ی نوێ بۆ {x['title']}.")
        broker=current_assignment(c,uid,"broker")
        if broker: notice(c,broker["agent_id"],f"{label(kind)}ی نوێ بۆ {x['title']}.")
        audit(c,u["id"],"apply","application",aid);return {"id":aid}

@app.post("/api/applications/{aid}/review")
def review_application(aid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        a=must(c,"applications",aid);require(can_unit(c,u,unit(c,a["unit_id"]),"broker"))
        status=choice(data,"status",{"Approved","Rejected"})
        require(a["status"]=="Submitted","Already reviewed.",409)
        c.execute("UPDATE applications SET status=? WHERE id=?",(status,aid));notice(c,a["renter_id"],f"{label(a['kind'])} ژمارە {aid}: {label(status)}.");audit(c,u["id"],status,"application",aid);return {"ok":True}

@app.get("/api/templates")
def templates(u=Depends(auth)):
    with db() as c:
        return all_rows(c,"SELECT * FROM legal_templates ORDER BY id DESC") if admin(u) else all_rows(c,"SELECT * FROM legal_templates WHERE approved=1 AND effective<=? AND (demo=0 OR ?=0)",(today(),int(PRODUCTION)))

@app.post("/api/templates")
def create_template(data:dict,u=Depends(auth)):
    require(admin(u))
    with db(True) as c:
        id=insert(c,"legal_templates",title=txt(data,"title",required=True,limit=120),version=txt(data,"version",required=True,limit=30),language=choice(data,"language",{"en","ku","ar"}),body=txt(data,"body",required=True,limit=50000),effective=iso(data,"effective",today()))
        audit(c,u["id"],"create","template",id);return {"id":id}

@app.post("/api/templates/{tid}/approve")
def approve_template(tid:int,data:dict,u=Depends(auth)):
    require(admin(u))
    with db(True) as c:
        t=must(c,"legal_templates",tid);require(not t["approved"],"Approved templates are immutable.",409)
        reviewer=txt(data,"reviewer",required=True,limit=150);ref=txt(data,"approval_ref",required=True,limit=500)
        require(data.get("qualified_review") is True,"Qualified local legal review must be documented.",422)
        c.execute("UPDATE legal_templates SET approved=1,reviewer=?,approval_ref=? WHERE id=?",(reviewer,ref,tid));audit(c,u["id"],"approve","template",tid,ref);return {"ok":True}

@app.get("/api/contracts")
def contracts(u=Depends(auth)):
    with db() as c: return [k for k in all_rows(c,"SELECT k.*,p.title,x.name unit_name,o.name owner_name,r.name renter_name FROM contracts k JOIN units x ON x.id=k.unit_id JOIN properties p ON p.id=x.property_id JOIN users o ON o.id=k.owner_id JOIN users r ON r.id=k.renter_id ORDER BY k.id DESC") if can_contract(c,u,k)]

@app.post("/api/contracts")
def create_contract(data:dict,u=Depends(auth)):
    with db(True) as c:
        x=unit(c,integer(data,"unit_id",minval=1));require(can_unit(c,u,x,"broker") and x["verified"])
        renter=integer(data,"renter_id",minval=1);require(user_has(c,renter,"renter") and renter!=x["owner_id"],"Valid renter required.",422)
        require(admin(u) or bool(one(c,"SELECT id FROM applications WHERE unit_id=? AND renter_id=? AND kind='application' AND status='Approved'",(x["id"],renter))),"An approved rental application is required.",409)
        t=must(c,"legal_templates",integer(data,"template_id",minval=1))
        require(t["approved"] and t["effective"]<=today() and (not PRODUCTION or not t["demo"]),"Approved legal template required.",409)
        starts=iso(data,"starts");ends=iso(data,"ends");require(starts<=ends,"Invalid date range.",422)
        require(not one(c,"SELECT id FROM contracts WHERE unit_id=? AND status NOT IN ('Terminated','Expired','Renewed','Rejected') AND starts<=? AND ends>=?",(x["id"],ends,starts)),"Unit already has an overlapping contract.",409)
        broker=current_assignment(c,x["id"],"broker");rent=monetary(data,"rent",str(Decimal(x["rent"])/100));require(rent>0,"Rent must be positive.",422)
        kid=insert(c,"contracts",unit_id=x["id"],owner_id=x["owner_id"],renter_id=renter,broker_id=broker["agent_id"] if broker else None,template_id=t["id"],template_snapshot=t["body"],starts=starts,ends=ends,rent=rent,deposit=monetary(data,"deposit",str(Decimal(x["deposit"])/100)),currency=x["currency"],due_day=integer(data,"due_day",1,1,28),terms=txt(data,"terms",required=True,limit=10000),maintenance_payer=choice(data,"maintenance_payer",{"owner","renter"},"owner"))
        k=must(c,"contracts",kid)
        insert(c,"deposits",contract_id=kid,holder_id=x["owner_id"],required=k["deposit"])
        # Snapshot fee rules at agreement creation; policy edits cannot retroactively charge existing leases.
        snapshot_fee_rules(c,k)
        # Fee and deposit amounts become visible with the contract, before approval.
        agreement_invoices(c,k)
        notice(c,renter,f"گرێبەستی ژمارە {kid} چاوەڕوانی پێداچوونەوەتە.");notice(c,k["owner_id"],f"گرێبەستی ژمارە {kid} چاوەڕوانی پێداچوونەوەتە.");audit(c,u["id"],"create","contract",kid);return {"id":kid}

@app.post("/api/contracts/{kid}/action")
def contract_action(kid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        k=contract(c,u,kid); action=choice(data,"action",{"approve","signature","formalities","activate","terminate","inspection","request_renewal","request_termination","reject"})
        evidence=txt(data,"evidence",limit=2000);status=k["status"]
        if action=="approve":
            require(u["id"] in (k["owner_id"],k["renter_id"]) and status=="Awaiting Approval","Only actual parties may approve pending terms.",409)
            column="owner_approved" if u["id"]==k["owner_id"] else "renter_approved"
            c.execute(f"UPDATE contracts SET {column}=1 WHERE id=?",(kid,))
            k=must(c,"contracts",kid)
            if k["owner_approved"] and k["renter_approved"]: c.execute("UPDATE contracts SET status='Awaiting Signature' WHERE id=?",(kid,))
        elif action=="reject":
            require(u["id"] in (k["owner_id"],k["renter_id"]) and status=="Awaiting Approval","Only pending agreement can be rejected.",409)
            require(not one(c,"SELECT id FROM invoices WHERE contract_id=? AND paid>0",(kid,)),"Payments already recorded; contact administrator.",409)
            c.execute("UPDATE contracts SET status='Rejected' WHERE id=?",(kid,))
        elif action=="signature":
            require(can_manage(c,u,k,"broker") and status=="Awaiting Signature" and evidence,"Documented signed copy required.",409)
            c.execute("UPDATE contracts SET signature_ref=?,status='Awaiting Legal Formalities' WHERE id=?",(evidence,kid))
        elif action=="formalities":
            require(admin(u) and status=="Awaiting Legal Formalities" and evidence and data.get("legal_review") is True,"Administrator must document legal formalities review.",409)
            c.execute("UPDATE contracts SET legal_ref=?,reviewed=1,status='Awaiting Required Payments' WHERE id=?",(evidence,kid))
        elif action=="activate":
            require(can_manage(c,u,k,"broker") and status=="Awaiting Required Payments","Contract is not ready.",409)
            t=must(c,"legal_templates",k["template_id"])
            require(k["owner_approved"] and k["renter_approved"] and k["signature_ref"] and k["reviewed"] and t["approved"] and (not PRODUCTION or not t["demo"]),"Legal or signature gate incomplete.",409)
            require(not one(c,"SELECT id FROM invoices WHERE contract_id=? AND period='initial' AND paid<amount",(kid,)),"Required deposit and fees must be paid.",409)
            require(not one(c,"SELECT id FROM contracts WHERE unit_id=? AND status='Active' AND id<>?",(k["unit_id"],kid)),"Unit already occupied.",409)
            require(k["starts"]<=today()<=k["ends"],"Activation must be within the agreed period.",409)
            c.execute("UPDATE contracts SET status='Active' WHERE id=?",(kid,));c.execute("UPDATE units SET status='Rented' WHERE id=?",(k["unit_id"],))
            k["status"]="Active";bill_period(c,k,today()[:7]);notice(c,k["renter_id"],"گرێبەستی کرێکەت چالاکە.")
        elif action=="inspection":
            require(can_manage(c,u,k) and evidence,"Inspection evidence required.",422)
            column=choice(data,"inspection",{"move_in","move_out"})
            c.execute(f"UPDATE deposits SET {column}=? WHERE contract_id=?",(evidence,kid))
        elif action=="terminate":
            require(admin(u) and status=="Active" and evidence and data.get("legal_review") is True,"Documented legal close-out required.",409)
            d=one(c,"SELECT * FROM deposits WHERE contract_id=?",(kid,))
            require(d["move_out"] and d["collected"]==d["refunded"]+d["deducted"],"Complete inspection and deposit settlement.",409)
            require(not one(c,"SELECT id FROM invoices WHERE contract_id=? AND paid<amount",(kid,)),"Unpaid invoices remain.",409)
            c.execute("UPDATE contracts SET status='Terminated' WHERE id=?",(kid,));c.execute("UPDATE units SET status='Available' WHERE id=?",(k["unit_id"],))
        else:
            require(u["id"] in (k["owner_id"],k["renter_id"]) and status=="Active","Only active contract parties may request this.",409)
            require(evidence,"Describe the request.",422)
            notice(c,k["owner_id"],f"گرێبەست ژمارە {kid}: {label(action)} داوا کرا.");notice(c,k["renter_id"],f"گرێبەست ژمارە {kid}: {label(action)} تۆمار کرا.")
        insert(c,"contract_events",contract_id=kid,actor_id=u["id"],action=action,evidence=evidence)
        audit(c,u["id"],action,"contract",kid,evidence);return {"ok":True}

@app.get("/api/contracts/{kid}/events")
def contract_events(kid:int,u=Depends(auth)):
    with db() as c: contract(c,u,kid);return all_rows(c,"SELECT * FROM contract_events WHERE contract_id=? ORDER BY id",(kid,))

@app.get("/api/contracts/{kid}/print",response_class=HTMLResponse)
def contract_print(kid:int,u=Depends(auth)):
    from html import escape
    with db() as c:
        k=contract(c,u,kid);x=unit(c,k["unit_id"]);t=must(c,"legal_templates",k["template_id"])
        o=must(c,"users",k["owner_id"]);r=must(c,"users",k["renter_id"])
        fees=all_rows(c,"SELECT category,amount,payer_id,currency FROM invoices WHERE contract_id=? AND period='initial'",(kid,))
        e=lambda v:escape(str(v))
        rows="".join(f"<tr><th>{e(a)}</th><td>{e(b)}</td></tr>" for a,b in [("گرێبەست",f"RS-{kid:06}"),("موڵک",x["title"]+" / "+x["name"]),("خاوەن موڵک",o["name"]),("کرێچی",r["name"]),("دەستپێک",k["starts"]),("کۆتایی",k["ends"]),("کرێ",f'{Decimal(k["rent"])/100:,.2f} {label(k["currency"])}'),("بارمتە",f'{Decimal(k["deposit"])/100:,.2f} {label(k["currency"])}'),("ڕۆژی پارەدان",k["due_day"]),("پارەدەری چاککردنەوە",label(k["maintenance_payer"])),("دۆخ",label(k["status"])),("نموونە",t["version"]),("بەڵگەی واژۆ",k["signature_ref"]),("ڕێکارە یاساییەکان",k["legal_ref"])])
        bills="".join(f"<li>{e(label(f['category']))} — {Decimal(f['amount'])/100:,.2f} {e(label(f['currency']))} — {'خاوەن موڵک' if f['payer_id']==o['id'] else 'کرێچی'}</li>" for f in fees)
        return f"""<!doctype html><html lang="ckb" dir="rtl"><meta charset="utf-8"><link rel="stylesheet" href="/static/print.css"><title>گرێبەستی کرێ {kid}</title><body><h1>RealStateFull | گرێبەستی کرێ</h1><p>بۆ هەڵگرتن بە شێوەی PDF، چەپکردنی وێبگەڕ بەکاربهێنە. ڕەوایی یاسایی بە ڕێکارە بەڵگەدارکراوەکانەوە بەستراوەتەوە.</p><table>{rows}</table><h2>مەرجەکان</h2><pre>{e(k['template_snapshot'])}\n\n{e(k['terms'])}</pre><h2>کرێیە سەرەتاییەکان</h2><ul>{bills}</ul><p>واژۆی خاوەن موڵک __________________ &nbsp; واژۆی کرێچی __________________</p></body></html>"""

@app.get("/api/services")
def services(u=Depends(auth)):
    with db() as c:
        return [s for s in all_rows(c,"SELECT s.*,k.unit_id,k.owner_id,k.renter_id FROM services s JOIN contracts k ON k.id=s.contract_id ORDER BY s.id") if can_contract(c,u,s)]

@app.post("/api/contracts/{kid}/services")
def add_service(kid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        k=contract(c,u,kid);require(can_manage(c,u,k))
        # Changes after consent require a separate documented agreement; not silently editable.
        require(k["status"]=="Awaiting Approval" and not k["owner_approved"] and not k["renter_approved"],"Configure charges before parties approve.",409)
        cat=choice(data,"category",{"Electricity","Water","Security","Maintenance","Other"})
        method=choice(data,"method",{"fixed","consumption","variable","one-time","shared"},"fixed")
        id=insert(c,"services",contract_id=kid,category=cat,method=method,amount=monetary(data,"amount"),payer=choice(data,"payer",{"owner","renter"},"renter"),recipient_id=k["owner_id"])
        audit(c,u["id"],"create","service",id);return {"id":id}

@app.post("/api/services/{sid}/reading")
def reading(sid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        s=must(c,"services",sid);k=contract(c,u,s["contract_id"]);require(can_manage(c,u,k) and k["status"]=="Active")
        require(s["method"] in ("consumption","variable","shared"),"Service does not use readings.",422)
        period=txt(data,"period",required=True,limit=7);require(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])",period) and k["starts"][:7]<=period<=min(today()[:7],k["ends"][:7]),"Invalid billing month.",422)
        prev=integer(data,"previous");current=integer(data,"current")
        require(current>=prev,"Meter reading cannot decrease.",422)
        last=one(c,"SELECT current FROM readings WHERE service_id=? AND period<? ORDER BY period DESC LIMIT 1",(sid,period))
        if s["method"]=="consumption" and last: require(prev==last["current"],"Previous reading must equal last recorded reading.",409)
        amount=(current-prev)*s["amount"] if s["method"]=="consumption" else monetary(data,"amount")
        id=insert(c,"readings",service_id=sid,period=period,previous=prev,current=current,amount=amount,evidence=txt(data,"evidence",required=True,limit=1000))
        bill_period(c,k,period);audit(c,u["id"],"record","reading",id);return {"id":id}

@app.post("/api/bill")
def bill(data:dict,u=Depends(auth)):
    period=txt(data,"period",today()[:7],True,7);require(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])",period) and period<=today()[:7],"Invalid month.",422)
    with db(True) as c:
        if admin(u): bill_all(c,period)
        else:
            k=contract(c,u,integer(data,"contract_id",minval=1));require(can_manage(c,u,k));bill_period(c,k,period)
        audit(c,u["id"],"run","billing",details=period);return {"ok":True}

def invoice_visible(c,u,a):
    k=must(c,"contracts",a["contract_id"])
    return admin(u) or a["payer_id"]==u["id"] or a["recipient_id"]==u["id"] or k["owner_id"]==u["id"] or bool(assigned(c,u,k["unit_id"],"manager"))

def invoice_rows(c,u):
    return [dict(a,balance=a["amount"]-a["paid"],status="Paid" if a["paid"]==a["amount"] else "Overdue" if a["due"]<today() else "Partial" if a["paid"] else "Due") for a in all_rows(c,"SELECT i.*,k.unit_id,k.status contract_status,p.title FROM invoices i JOIN contracts k ON k.id=i.contract_id JOIN units x ON x.id=k.unit_id JOIN properties p ON p.id=x.property_id WHERE k.status!='Rejected' ORDER BY due,id") if invoice_visible(c,u,a)]

@app.get("/api/invoices")
def invoices(u=Depends(auth)):
    with db() as c:return invoice_rows(c,u)

@app.get("/api/payments")
def payments(u=Depends(auth)):
    with db() as c:
        result=[]
        for p in all_rows(c,"SELECT p.*,u.name payer_name FROM payments p JOIN users u ON u.id=p.payer_id ORDER BY p.id DESC"):
            alloc=all_rows(c,"SELECT a.*,i.category,i.recipient_id,i.contract_id,i.payer_id FROM allocations a JOIN invoices i ON i.id=a.invoice_id WHERE a.payment_id=?",(p["id"],))
            if admin(u) or p["payer_id"]==u["id"] or (alloc and all(invoice_visible(c,u,a) for a in alloc)):
                result.append(dict(p,allocations=alloc))
        return result

@app.post("/api/payments")
def submit_payment(data:dict,u=Depends(auth)):
    alloc=data.get("allocations"); require(isinstance(alloc,list) and 0<len(alloc)<=100,"Select invoices.",422)
    reference=txt(data,"reference",required=True,limit=120)
    require(len(reference)>=4,"Enter a unique payment reference.",422)
    with db(True) as c:
        items=[];currency=None;seen=set()
        for a in alloc:
            require(isinstance(a,dict),"Invalid allocation.",422)
            iid=integer(a,"invoice_id",minval=1);require(iid not in seen,"Duplicate invoice.",422);seen.add(iid)
            inv=must(c,"invoices",iid);k=must(c,"contracts",inv["contract_id"])
            require(inv["payer_id"]==u["id"] and k["status"] in ("Awaiting Required Payments","Active"),"Invoice not payable by this user or payment not yet enabled.",403)
            val=monetary(a,"amount");require(0<val<=inv["amount"]-inv["paid"],"Amount exceeds balance or is zero.",422)
            currency=currency or inv["currency"];require(currency==inv["currency"],"Combine only matching currencies.",422)
            # Pending claims reserve the balance until a collector verifies/rejects.
            reserved=one(c,"SELECT coalesce(sum(a.amount),0) n FROM allocations a JOIN payments p ON p.id=a.payment_id WHERE a.invoice_id=? AND p.status='Pending'",(iid,))["n"]
            require(val<=inv["amount"]-inv["paid"]-reserved,"A payment claim is already pending for part of this balance.",409)
            items.append((iid,val))
        pid=insert(c,"payments",reference=reference,payer_id=u["id"],amount=sum(v for _,v in items),currency=currency,method=choice(data,"method",{"Cash","Bank transfer"}),evidence=txt(data,"evidence",required=True,limit=2000))
        for iid,val in items:
            insert(c,"allocations",payment_id=pid,invoice_id=iid,amount=val)
            inv=must(c,"invoices",iid);notice(c,inv["recipient_id"],f"پارەدانی {reference} چاوەڕوانی پشتڕاستکردنەوەیە.")
        audit(c,u["id"],"submit","payment",pid);return {"id":pid}

@app.post("/api/payments/{pid}/verify")
def payment_verify(pid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        p=must(c,"payments",pid);require(p["payer_id"]!=u["id"],"Payer cannot verify their own payment.")
        require(p["status"]=="Pending","Already processed.",409)
        alloc=all_rows(c,"SELECT i.* FROM allocations a JOIN invoices i ON i.id=a.invoice_id WHERE a.payment_id=?",(pid,))
        for a in alloc:
            k=must(c,"contracts",a["contract_id"])
            require(admin(u) or a["recipient_id"]==u["id"] or (bool(assigned(c,u,k["unit_id"],collect=True)) and a["category"] in ("Rent","Deposit","Electricity","Water","Security","Maintenance","Other")),"Payment requires authorized recipient or collector.")
        if data.get("decision")=="reject":
            reason=txt(data,"reason",required=True,limit=500)
            c.execute("UPDATE payments SET status='Rejected',verified_by=?,verified_at=? WHERE id=?",(u["id"],now(),pid));notice(c,p["payer_id"],"پارەدان ڕەتکرایەوە: "+reason);audit(c,u["id"],"reject","payment",pid,reason)
        else:
            require(data.get("confirmed") is True,"Confirm that actual funds were received and reconciled.",422)
            verify_payment(c,u,p)
        return {"ok":True}

@app.get("/api/payments/{pid}/receipt",response_class=HTMLResponse)
def receipt(pid:int,u=Depends(auth)):
    from html import escape
    with db() as c:
        p=must(c,"payments",pid)
        alloc=all_rows(c,"SELECT a.amount allocated,i.* FROM allocations a JOIN invoices i ON i.id=a.invoice_id WHERE a.payment_id=?",(pid,))
        require(p["status"]=="Verified" and (admin(u) or p["payer_id"]==u["id"] or all(invoice_visible(c,u,a) for a in alloc)),"Verified receipt unavailable.",404)
        payer=must(c,"users",p["payer_id"]); rows="".join(f"<tr><td>{a['id']}</td><td>{escape(label(a['category']))}</td><td>{Decimal(a['allocated'])/100:,.2f}</td></tr>" for a in alloc)
        return f"""<!doctype html><html lang="ckb" dir="rtl"><meta charset="utf-8"><link rel="stylesheet" href="/static/print.css"><title>پسوڵەی پارەدان {pid}</title><h1>پسوڵەی پارەدان</h1><p>ژمارەی مامەڵە: {escape(p['reference'])} · پشتڕاستکراوە: {escape(p['verified_at'])}</p><p>پارەدەر: {escape(payer['name'])} · شێواز: {escape(label(p['method']))}</p><table><tr><th>پسوڵە</th><th>جۆر</th><th>بڕ</th></tr>{rows}</table><h2>کۆی گشتی: {Decimal(p['amount'])/100:,.2f} {escape(label(p['currency']))}</h2><p>تۆماری پارەی وەرگیراو لە دەرەوەی سیستەمە؛ پشتڕاستکردنەوەی بانکی نییە.</p></html>"""

@app.get("/api/deposits")
def deposits(u=Depends(auth)):
    with db() as c:
        return [d for d in all_rows(c,"SELECT d.*,k.currency,k.owner_id,k.renter_id,k.unit_id,k.status FROM deposits d JOIN contracts k ON k.id=d.contract_id") if can_contract(c,u,d)]

@app.post("/api/contracts/{kid}/deposit-settle")
def deposit_settle(kid:int,data:dict,u=Depends(auth)):
    require(admin(u))
    with db(True) as c:
        k=contract(c,u,kid);d=one(c,"SELECT * FROM deposits WHERE contract_id=?",(kid,))
        require(k["status"]=="Active" and d["move_out"],"Move-out inspection required.",409)
        require(data.get("authorized") is True,"Document authorization from parties and applicable legal review.",422)
        refund=monetary(data,"refund");deduction=monetary(data,"deduction");evidence=txt(data,"evidence",required=True,limit=2000)
        require(0<refund+deduction<=d["collected"]-d["refunded"]-d["deducted"],"Exceeds remaining held deposit.",422)
        c.execute("UPDATE deposits SET refunded=refunded+?,deducted=deducted+? WHERE contract_id=?",(refund,deduction,kid))
        event=f"deposit-settlement:{kid}:{secrets.token_hex(8)}"
        post(c,event,k,"Deposit refund paid",k["renter_id"],refund,"Deposit liability",d["holder_id"])
        post(c,event,k,"Authorized deposit deduction",k["owner_id"],deduction,"Deposit liability",d["holder_id"])
        audit(c,u["id"],"settle","deposit",kid,evidence);notice(c,k["renter_id"],"یەکلاییکردنەوەی بارمتە تۆمار کرا.");return {"ok":True}

@app.get("/api/maintenance")
def maintenance(u=Depends(auth)):
    with db() as c:
        return [m for m in all_rows(c,"SELECT m.*,k.unit_id,k.owner_id,k.renter_id,k.currency,p.title FROM maintenance m JOIN contracts k ON k.id=m.contract_id JOIN units x ON x.id=k.unit_id JOIN properties p ON p.id=x.property_id ORDER BY m.id DESC") if m["requester_id"]==u["id"] or u["id"]==m["renter_id"] or can_manage(c,u,m)]

@app.post("/api/contracts/{kid}/maintenance")
def create_maintenance(kid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        k=contract(c,u,kid);require(k["status"]=="Active" and (k["renter_id"]==u["id"] or can_manage(c,u,k)))
        id=insert(c,"maintenance",contract_id=kid,requester_id=u["id"],category=choice(data,"category",{"Electrical","Plumbing","Water","HVAC","Structural","Security","General"}),description=txt(data,"description",required=True,limit=3000),urgency=choice(data,"urgency",{"Low","Normal","Urgent"},"Normal"),appointment=txt(data,"appointment",limit=100),evidence=txt(data,"evidence",limit=1000))
        manager=current_assignment(c,k["unit_id"],"manager")
        notice(c,manager["agent_id"] if manager else k["owner_id"],f"داواکاری چاککردنەوە ژمارە {id} نێردرا.")
        audit(c,u["id"],"submit","maintenance",id);return {"id":id}

@app.post("/api/maintenance/{mid}/action")
def maintenance_action(mid:int,data:dict,u=Depends(auth)):
    with db(True) as c:
        m=must(c,"maintenance",mid);k=contract(c,u,m["contract_id"]);require(can_manage(c,u,k))
        target=choice(data,"status",{"Under Review","Awaiting Approval","Approved","Scheduled","In Progress","Completed","Rejected"})
        graph={"Submitted":{"Under Review","Rejected"},"Under Review":{"Awaiting Approval","Rejected"},"Awaiting Approval":{"Approved","Rejected"},"Approved":{"Scheduled","In Progress"},"Scheduled":{"In Progress"},"In Progress":{"Completed"}}
        require(target in graph.get(m["status"],set()),"Invalid status transition.",409)
        if target=="Awaiting Approval":
            c.execute("UPDATE maintenance SET estimate=?,contractor=? WHERE id=?",(monetary(data,"estimate"),txt(data,"contractor",required=True,limit=150),mid));notice(c,k["owner_id"],f"چاککردنەوە ژمارە {mid} پێویستی بە پەسەندکردنی خاوەن موڵک هەیە.")
        if target=="Approved":
            require(admin(u) or k["owner_id"]==u["id"],"Only owner or authorized administrator may approve.")
            c.execute("UPDATE maintenance SET approved=1 WHERE id=?",(mid,))
        if target=="Scheduled": c.execute("UPDATE maintenance SET appointment=? WHERE id=?",(txt(data,"appointment",required=True,limit=100),mid))
        if target=="Completed":
            amount=monetary(data,"actual");receipt_ref=txt(data,"receipt",required=True,limit=1000)
            require(m["approved"] and amount<=m["estimate"],"Cost exceeds authorized estimate.",409)
            c.execute("UPDATE maintenance SET actual=?,receipt=? WHERE id=?",(amount,receipt_ref,mid))
            if amount and k["maintenance_payer"]=="renter":
                invoice(c,k,k["renter_id"],k["owner_id"],"Maintenance",f"maintenance:{mid}",today()[:7],amount,today())
            if amount: post(c,f"maintenance:{mid}",k,"Maintenance expense liability",k[k["maintenance_payer"]+"_id"],amount,"Maintenance expense",k[k["maintenance_payer"]+"_id"])
        c.execute("UPDATE maintenance SET status=? WHERE id=?",(target,mid))
        notice(c,k["renter_id"],f"چاککردنەوە ژمارە {mid}: {label(target)}.");audit(c,u["id"],target,"maintenance",mid);return {"ok":True}

@app.get("/api/users")
def users(u=Depends(auth)):
    require(admin(u))
    with db() as c:
        return [dict(x,roles=[r["role"] for r in all_rows(c,"SELECT role FROM user_roles WHERE user_id=?",(x["id"],))]) for x in all_rows(c,"SELECT id,name,email,verified,active,internal_agent FROM users ORDER BY id")]

@app.post("/api/users/{uid}/update")
def update_user(uid:int,data:dict,u=Depends(auth)):
    require(admin(u))
    with db(True) as c:
        target=must(c,"users",uid)
        if "roles" in data:
            vals=data["roles"];require(isinstance(vals,list) and vals and all(r in ROLES for r in vals),"Invalid roles.",422)
            require(uid!=u["id"] or "admin" in vals,"Cannot remove own administrator role.",422)
            # Do not silently make an existing property owner or tenant disappear.
            for r in set(vals): c.execute("INSERT INTO user_roles(user_id,role) VALUES (?,?) ON CONFLICT DO NOTHING",(uid,r))
        if "verified" in data: c.execute("UPDATE users SET verified=? WHERE id=?",(int(data["verified"] is True),uid))
        if "active" in data:
            require(uid!=u["id"] or data["active"] is True,"Cannot deactivate own account.",422)
            c.execute("UPDATE users SET active=? WHERE id=?",(int(data["active"] is True),uid))
        if "internal_agent" in data:
            require(user_has(c,uid,"agent"),"System Agent requires an agent role.",422)
            c.execute("UPDATE users SET internal_agent=? WHERE id=?",(int(data["internal_agent"] is True),uid))
        audit(c,u["id"],"update","user",uid);return {"ok":True}

@app.get("/api/renters")
def renter_directory(u=Depends(auth)):
    require(role(u,"admin","owner","agent"))
    with db() as c:
        # Only applicants attached to properties within your authorized scope.
        if admin(u): return all_rows(c,"SELECT DISTINCT u.id,u.name FROM users u JOIN user_roles r ON r.user_id=u.id WHERE r.role='renter' AND u.active=1")
        ids={a["renter_id"] for a in all_rows(c,"SELECT * FROM applications") if can_unit(c,u,unit(c,a["unit_id"]),"broker")}
        return [{"id":id,"name":must(c,"users",id)["name"]} for id in ids]

@app.get("/api/fees")
def fees(u=Depends(auth)):
    require(admin(u))
    with db() as c:return all_rows(c,"SELECT * FROM fee_rules ORDER BY id DESC")
@app.post("/api/fees")
def add_fee(data:dict,u=Depends(auth)):
    require(admin(u))
    with db(True) as c:
        mode=choice(data,"mode",{"fixed","percent"});rid=integer(data,"recipient_id",u["id"],1);must(c,"users",rid)
        uid=integer(data,"unit_id") or None
        if uid: unit(c,uid)
        id=insert(c,"fee_rules",label=txt(data,"label",required=True,limit=100),kind=choice(data,"kind",{"platform_contract","platform_rent","platform_service"}),payer=choice(data,"payer",{"owner","renter"}),recipient_id=rid,mode=mode,value=monetary(data,"value") if mode=="fixed" else percentage(data,"value"),unit_id=uid,effective=iso(data,"effective",today()))
        audit(c,u["id"],"create","fee",id);return {"id":id}
@app.post("/api/fees/{fid}/approve")
def approve_fee(fid:int,u=Depends(auth)):
    require(admin(u))
    with db(True) as c:
        must(c,"fee_rules",fid);c.execute("UPDATE fee_rules SET approved=1 WHERE id=?",(fid,));audit(c,u["id"],"approve","fee",fid);return {"ok":True}

@app.get("/api/notices")
def notices(u=Depends(auth)):
    with db() as c: return all_rows(c,"SELECT * FROM notices WHERE user_id=? ORDER BY id DESC LIMIT 200",(u["id"],))
@app.post("/api/notices/read")
def read_notices(u=Depends(auth)):
    with db(True) as c:c.execute("UPDATE notices SET seen=1 WHERE user_id=?",(u["id"],));return {"ok":True}
@app.get("/api/audit")
def get_audit(u=Depends(auth)):
    require(admin(u))
    with db() as c:return all_rows(c,"SELECT a.*,u.name actor FROM audit a LEFT JOIN users u ON u.id=a.actor_id ORDER BY a.id DESC LIMIT 300")

@app.get("/api/dashboard")
def dashboard(u=Depends(auth)):
    with db() as c:
        unit_rows=[x for r in all_rows(c,"SELECT id FROM units") if can_unit(c,u,x:=unit(c,r["id"]))]
        ks=[k for k in all_rows(c,"SELECT * FROM contracts") if can_contract(c,u,k)]
        inv=invoice_rows(c,u);active=[k for k in ks if k["status"]=="Active"]
        # Per-currency totals; do not aggregate IQD and USD.
        totals={}
        for a in inv:
            bucket=totals.setdefault(a["currency"],{})
            cat=bucket.setdefault(a["category"],{"billed":0,"paid":0,"outstanding":0,"payable":0,"receivable":0})
            cat["billed"]+=a["amount"];cat["paid"]+=a["paid"];cat["outstanding"]+=a["balance"]
            if a["payer_id"]==u["id"]:cat["payable"]+=a["balance"]
            if a["recipient_id"]==u["id"]:cat["receivable"]+=a["balance"]
        return {"units":len(unit_rows),"available":sum(x["status"]=="Available" for x in unit_rows),"occupied":sum(x["status"]=="Rented" for x in unit_rows),"active_contracts":len(active),"expiring":sum(today()<=k["ends"]<=(date.today()+timedelta(days=60)).isoformat() for k in active),"totals":totals,"unread":one(c,"SELECT count(*) n FROM notices WHERE user_id=? AND seen=0",(u["id"],))["n"],"maintenance":sum(m["status"] not in ("Completed","Rejected") for m in all_rows(c,"SELECT m.*,k.unit_id,k.owner_id,k.renter_id FROM maintenance m JOIN contracts k ON k.id=m.contract_id") if m["renter_id"]==u["id"] or can_manage(c,u,m))}

@app.get("/api/ledger")
def ledger(u=Depends(auth)):
    with db() as c:
        return [r for r in all_rows(c,"SELECT l.*,k.unit_id,k.owner_id,k.renter_id FROM ledger l JOIN contracts k ON k.id=l.contract_id ORDER BY l.id DESC") if admin(u) or r["owner_id"]==u["id"] or r["party_id"]==u["id"] or bool(assigned(c,u,r["unit_id"],"manager"))]

@app.get("/api/reports/invoices.csv")
def export_invoices(currency:str="",category:str="",start:str="",end:str="",u=Depends(auth)):
    with db() as c: rows=invoice_rows(c,u)
    out=io.StringIO();w=csv.writer(out);w.writerow(["پسوڵە","موڵک","جۆر","ماوە","دراو","بڕی پسوڵە","دراوە","قەرز","بەرواری پارەدان","دۆخ"])
    def safe(s):
        s=str(s);return "'"+s if s.startswith(("=","+","-","@","\t","\r")) else s
    for a in rows:
        if currency and a["currency"]!=currency or category and a["category"]!=category or start and a["due"]<start or end and a["due"]>end:continue
        w.writerow([a["id"],safe(a["title"]),label(a["category"]),label(a["period"]),label(a["currency"]),str(Decimal(a["amount"])/100),str(Decimal(a["paid"])/100),str(Decimal(a["balance"])/100),a["due"],label(a["status"])])
    return Response("\ufeff"+out.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":"attachment; filename=invoices.csv"})

def document_allowed(c,u,d,write=False):
    if d["contract_id"]:
        k=must(c,"contracts",d["contract_id"])
        if d["purpose"]=="identity":
            return can_contract(c,u,k) and (admin(u) or d["uploader_id"]==u["id"] or (not write and k["owner_id"]==u["id"]))
        return can_contract(c,u,k)
    x=unit(c,d["unit_id"])
    return admin(u) or x["owner_id"]==u["id"]

@app.get("/api/documents")
def list_documents(u=Depends(auth)):
    with db() as c:
        return [d for d in all_rows(c,"SELECT id,uploader_id,unit_id,contract_id,name,media,purpose,size,digest,created FROM documents ORDER BY id DESC") if document_allowed(c,u,d)]

@app.post("/api/documents")
async def upload_document(request:Request, name:str, purpose:str, unit_id:int=0, contract_id:int=0,u=Depends(auth)):
    require(bool(unit_id)!=bool(contract_id),"Select one property unit or lease.",422)
    require(purpose in ("ownership","identity","signed contract","legal evidence","maintenance","inspection","payment evidence","other"),"Invalid document purpose.",422)
    name=Path(name.replace("\\","/")).name
    require(name and len(name)<=150 and not any(ord(v)<32 for v in name),"Invalid filename.",422)
    chunks=[]; size=0
    async for chunk in request.stream():
        size+=len(chunk);require(size<=10*1024*1024,"File exceeds 10 MB.",413);chunks.append(chunk)
    content=b"".join(chunks)
    if content.startswith(b"%PDF-"): media="application/pdf"
    elif content.startswith(bytes.fromhex("89504e470d0a1a0a")): media="image/png"
    elif content.startswith(bytes.fromhex("ffd8ff")): media="image/jpeg"
    else: fail("Only PDF, PNG or JPEG files are allowed.",415)
    with db(True) as c:
        d={"contract_id":contract_id or None,"unit_id":unit_id or None,"uploader_id":u["id"],"purpose":purpose}
        require(document_allowed(c,u,d,True))
        id=insert(c,"documents",**d,name=name,media=media,size=size,digest=hashlib.sha256(content).hexdigest(),content=content)
        audit(c,u["id"],"upload","document",id,purpose);return {"id":id,"reference":f"Document #{id}"}

@app.get("/api/documents/{did}")
def download_document(did:int,u=Depends(auth)):
    from urllib.parse import quote
    with db() as c:
        d=must(c,"documents",did);require(document_allowed(c,u,d))
        return Response(bytes(d["content"]),media_type="application/octet-stream",headers={"Content-Disposition":"attachment; filename*=UTF-8''"+quote(d["name"]),"X-Content-Type-Options":"nosniff"})

@app.get("/api/settlements")
def settlements(u=Depends(auth)):
    with db() as c:
        return [r for r in all_rows(c,"SELECT s.*,k.unit_id,k.owner_id,k.renter_id FROM settlements s JOIN contracts k ON k.id=s.contract_id ORDER BY s.id DESC") if admin(u) or r["recipient_id"]==u["id"] or can_manage(c,u,r)]

@app.get("/api/owner-statements")
def owner_statements(u=Depends(auth)):
    with db() as c:
        ks=[k for k in all_rows(c,"SELECT k.*,p.title FROM contracts k JOIN units x ON x.id=k.unit_id JOIN properties p ON p.id=x.property_id WHERE k.status!='Rejected'") if admin(u) or can_manage(c,u,k)]
        result=[]
        for k in ks:
            q=lambda cat,col:one(c,f"SELECT coalesce(sum({col}),0) total FROM invoices WHERE contract_id=? AND category=?",(k["id"],cat))["total"]
            rent=q("Rent","paid"); management=q("Management fee","amount")
            owner_brokerage=one(c,"SELECT coalesce(sum(amount),0) total FROM invoices WHERE contract_id=? AND category='Brokerage' AND payer_id=?",(k["id"],k["owner_id"]))["total"]
            owner_maintenance=one(c,"SELECT coalesce(sum(actual),0) total FROM maintenance WHERE contract_id=? AND status='Completed'",(k["id"],))["total"] if k["maintenance_payer"]=="owner" else 0
            platform=one(c,"SELECT coalesce(sum(amount),0) total FROM invoices WHERE contract_id=? AND category='Platform fee' AND payer_id=?",(k["id"],k["owner_id"]))["total"]
            settlements=one(c,"SELECT coalesce(sum(amount),0) total FROM settlements WHERE contract_id=?",(k["id"],))["total"]
            result.append({"contract_id":k["id"],"property":k["title"],"currency":k["currency"],"expected_rent":q("Rent","amount"),"collected_rent":rent,"management_fees":management,"owner_brokerage":owner_brokerage,"owner_maintenance":owner_maintenance,"owner_platform":platform,"net_rent":rent-management-owner_brokerage-owner_maintenance-platform,"recorded_external_settlements":settlements})
        return result

@app.post("/api/contracts/{kid}/settlement")
def record_settlement(kid:int,data:dict,u=Depends(auth)):
    require(admin(u),"Settlement accounting requires an authorized administrator.")
    with db(True) as c:
        k=contract(c,u,kid); amount=monetary(data,"amount");evidence=txt(data,"evidence",required=True,limit=2000)
        require(data.get("confirmed") is True and amount>0,"Document an actual external disbursement.",422)
        require(not one(c,"SELECT id FROM settlements WHERE contract_id=? AND evidence=?",(kid,evidence)),"Settlement already recorded.",409)
        received=one(c,"SELECT coalesce(sum(p.amount),0) total FROM allocations p JOIN invoices i ON i.id=p.invoice_id JOIN payments t ON t.id=p.payment_id WHERE i.contract_id=? AND i.category='Rent' AND t.status='Verified'",(kid,))["total"]
        recorded=one(c,"SELECT coalesce(sum(amount),0) total FROM settlements WHERE contract_id=?",(kid,))["total"]
        require(recorded+amount<=received,"Settlement exceeds collected rent.",422)
        sid=insert(c,"settlements",contract_id=kid,recipient_id=k["owner_id"],currency=k["currency"],amount=amount,evidence=evidence)
        post(c,f"settlement:{sid}",k,"External owner settlement",k["owner_id"],amount,"External settlement clearing")
        audit(c,u["id"],"record","settlement",sid,evidence); return {"id":sid}

@app.get("/api/health")
def health():
    with db() as c: c.execute("SELECT 1")
    return {"status":"ok"}

app.mount("/static",StaticFiles(directory=STATIC),name="static")
@app.get("/",include_in_schema=False)
def home():return FileResponse(STATIC/"index.html")
@app.get("/manifest.webmanifest",include_in_schema=False)
def manifest():return FileResponse(STATIC/"manifest.webmanifest",media_type="application/manifest+json")
@app.get("/sw.js",include_in_schema=False)
def sw():return FileResponse(STATIC/"sw.js",media_type="application/javascript",headers={"Service-Worker-Allowed":"/"})
