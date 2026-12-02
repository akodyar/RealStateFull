from calendar import monthrange
from .access import *

def post(c,event,k,account,party,amount,contra="Recorded receipts",contra_party=None):
    if not amount: return
    require(amount>0,"Invalid ledger amount.",422)
    insert(c,"ledger",event=event,contract_id=k["id"],account=contra,party_id=contra_party,currency=k["currency"],debit=amount)
    insert(c,"ledger",event=event,contract_id=k["id"],account=account,party_id=party,currency=k["currency"],credit=amount)

def invoice(c,k,payer,recipient,category,source,period,amount,due):
    if amount<=0: return None
    existing=one(c,"SELECT id FROM invoices WHERE contract_id=? AND category=? AND source=? AND period=?",(k["id"],category,source,period))
    if existing: return existing["id"]
    iid=insert(c,"invoices",contract_id=k["id"],payer_id=payer,recipient_id=recipient,category=category,period=period,source=source,amount=amount,currency=k["currency"],due=due)
    notice(c,payer,f"پسوڵەی نوێی {label(category)} ژمارە {iid}.")
    return iid

def snapshot_fee_rules(c,k):
    rows=all_rows(c,"SELECT * FROM fee_rules WHERE approved=1 AND effective<=? AND (unit_id=? OR unit_id IS NULL) ORDER BY (unit_id IS NOT NULL) DESC,effective DESC,id DESC",(today(),k["unit_id"]))
    seen=set()
    for r in rows:
        key=(r["kind"],r["payer"],r["label"])
        if key not in seen:
            seen.add(key);insert(c,"contract_fee_rules",contract_id=k["id"],fee_id=r["id"])

def fee_rules(c,k,kind):
    return all_rows(c,"SELECT f.* FROM fee_rules f JOIN contract_fee_rules cf ON cf.fee_id=f.id WHERE cf.contract_id=? AND f.kind=?",(k["id"],kind))

def agreement_invoices(c,k):
    invoice(c,k,k["renter_id"],k["owner_id"],"Deposit","deposit","initial",k["deposit"],today())
    broker=current_assignment(c,k["unit_id"],"broker")
    if broker and broker["agent_id"]==k["broker_id"]:
        for payer in ("owner","renter"):
            invoice(c,k,k[payer+"_id"],broker["agent_id"],"Brokerage",f"broker:{broker['id']}:{payer}","initial",fee(k["rent"],broker[payer+"_fee"],broker["fee_mode"]),today())
    for r in fee_rules(c,k,"platform_contract"):
        invoice(c,k,k[r["payer"]+"_id"],r["recipient_id"],"Platform fee",f"rule:{r['id']}","initial",fee(k["rent"],r["value"],r["mode"]),today())

def bill_period(c,k,period):
    # Idempotency: the rent and each configurable service have a unique source and period.
    year,month=map(int,period.split("-"))
    first=date(year,month,1); last=date(year,month,monthrange(year,month)[1])
    if k["status"]!="Active" or k["starts"]>last.isoformat() or k["ends"]<first.isoformat(): return
    due=max(k["starts"],date(year,month,k["due_day"]).isoformat())
    invoice(c,k,k["renter_id"],k["owner_id"],"Rent","rent",period,k["rent"],due)
    for s in all_rows(c,"SELECT * FROM services WHERE contract_id=? AND active=1",(k["id"],)):
        if s["method"]=="fixed": amount=s["amount"]
        elif s["method"]=="one-time":
            if one(c,"SELECT id FROM invoices WHERE contract_id=? AND source=?",(k["id"],f"service:{s['id']}")): continue
            amount=s["amount"]
        else:
            reading=one(c,"SELECT * FROM readings WHERE service_id=? AND period=?",(s["id"],period))
            if not reading: continue
            amount=reading["amount"]
        invoice(c,k,k[s["payer"]+"_id"],s["recipient_id"],s["category"],f"service:{s['id']}",period,amount,due)
    # Other period fees are snapshotted at invoice creation.
    manager=current_assignment(c,k["unit_id"],"manager",first.isoformat())
    if manager and manager["fee_basis"] in ("fixed","contractual"):
        amount=fee(k["rent"],manager["fee_value"],"fixed" if manager["fee_basis"]=="fixed" else "percent")
        invoice(c,k,k["owner_id"],manager["agent_id"],"Management fee",f"manager:{manager['id']}",period,amount,due)
    for r in fee_rules(c,k,"platform_rent"):
        invoice(c,k,k[r["payer"]+"_id"],r["recipient_id"],"Platform fee",f"rule:{r['id']}",period,fee(k["rent"],r["value"],r["mode"]),due)
    service_total=one(c,"SELECT coalesce(sum(amount),0) total FROM invoices WHERE contract_id=? AND period=? AND source LIKE 'service:%'",(k["id"],period))["total"]
    if service_total:
        for r in fee_rules(c,k,"platform_service"):
            invoice(c,k,k[r["payer"]+"_id"],r["recipient_id"],"Platform fee",f"rule:{r['id']}",period,fee(service_total,r["value"],r["mode"]),due)

def bill_all(c,period):
    for k in all_rows(c,"SELECT * FROM contracts WHERE status='Active'"): bill_period(c,k,period)

def verify_payment(c,u,p):
    require(p["status"]=="Pending","Payment already processed.",409)
    allocations=all_rows(c,"SELECT a.amount allocated,i.* FROM allocations a JOIN invoices i ON i.id=a.invoice_id WHERE payment_id=?",(p["id"],))
    require(bool(allocations) and sum(a["allocated"] for a in allocations)==p["amount"],"Invalid payment allocation.",409)
    for a in allocations:
        k=must(c,"contracts",a["contract_id"])
        require(can_collect(c,u,k) or (a["recipient_id"]==u["id"] and u["id"]!=p["payer_id"]),"No collection authority.")
        require(a["payer_id"]==p["payer_id"] and a["currency"]==p["currency"],"Payer or currency mismatch.",409)
        require(a["allocated"]<=a["amount"]-a["paid"],"Invoice balance changed; reject and resubmit this payment.",409)
    for a in allocations:
        k=must(c,"contracts",a["contract_id"]); amount=a["allocated"]
        c.execute("UPDATE invoices SET paid=paid+? WHERE id=?",(amount,a["id"]))
        account={"Deposit":"Deposit liability","Rent":"Owner rental receipts","Brokerage":"Brokerage commission","Management fee":"Management fee","Platform fee":"Platform revenue"}.get(a["category"],"Service / maintenance receipts")
        post(c,f"payment:{p['id']}:{a['id']}",k,account,a["recipient_id"],amount,contra_party=p["payer_id"])
        if a["category"]=="Deposit":
            c.execute("UPDATE deposits SET collected=collected+? WHERE contract_id=?",(amount,k["id"]))
        elif a["category"]=="Rent":
            manager=current_assignment(c,k["unit_id"],"manager")
            if manager and manager["fee_basis"]=="collected":
                # Cumulative calculation avoids rounding drift across partial payments for this assignment.
                totals=one(c,"SELECT coalesce(sum(amount),0) base,coalesce(sum(fee),0) earned FROM management_bases WHERE assignment_id=? AND invoice_id=?",(manager["id"],a["id"]))
                commission=max(0,fee(totals["base"]+amount,manager["fee_value"],"percent")-totals["earned"])
                insert(c,"management_bases",assignment_id=manager["id"],payment_id=p["id"],invoice_id=a["id"],amount=amount,fee=commission)
                invoice(c,k,k["owner_id"],manager["agent_id"],"Management fee",f"collected:{manager['id']}:{p['id']}:{a['id']}",a["period"],commission,today())
        notice(c,a["payer_id"],f"پارەدانی {p['reference']} بۆ {label(a['category'])} پشتڕاست کرایەوە.")
    c.execute("UPDATE payments SET status='Verified',verified_by=?,verified_at=? WHERE id=?",(u["id"],now(),p["id"]))
    audit(c,u["id"],"verify","payment",p["id"])
