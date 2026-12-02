"""Transactional integration tests against an isolated PostgreSQL schema."""
import os, unittest, secrets
from postgres_test_support import isolated_postgres
from datetime import date, timedelta
from fastapi.testclient import TestClient
import app.db as database
from app.main import app
from app.finance import fee

class RentalFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.isolation=isolated_postgres()
        print("Database test engine:",cls.isolation.__enter__())
        cls.addClassCleanup(cls.isolation.__exit__,None,None,None)
        password=secrets.token_urlsafe(24)
        os.environ["DEMO_PASSWORD"]=password
        cls.runtime=TestClient(app)
        cls.runtime.__enter__()
        cls.clients={}
        for role in ("admin","owner","agent","system","renter","renter2"):
            c=TestClient(app)
            response=c.post("/api/login",json={"email":role+"@demo.test","password":password})
            assert response.status_code==200,response.text
            c.headers["X-CSRF-Token"]=response.json()["csrf"]
            cls.clients[role]=c
    @classmethod
    def tearDownClass(cls):
        for c in cls.clients.values(): c.close()
        cls.runtime.__exit__(None,None,None)
    def get(self,role,path):
        r=self.clients[role].get("/api"+path);self.assertEqual(r.status_code,200,r.text);return r.json()
    def post(self,role,path,body=None,status=200):
        r=self.clients[role].post("/api"+path,json=body or {});self.assertEqual(r.status_code,status,r.text);return r.json()
    def test_01_security_and_scope(self):
        self.assertTrue(self.get("admin","/health"))
        listings=self.runtime.get("/api/listings").json()
        self.assertEqual(len(listings),3)
        self.assertNotIn("owner_id",listings[0]);self.assertNotIn("ownership_ref",listings[0])
        self.assertEqual(self.clients["renter"].get("/api/users").status_code,403)
        self.assertEqual(self.clients["renter2"].get("/api/contracts/1/print").status_code,403)
        self.assertEqual(self.clients["renter"].get("/api/units").json(),[])
        self.assertEqual(self.clients["renter2"].get("/api/invoices").json(),[])
        r=self.clients["renter"].post("/api/notices/read",json={},headers={"X-CSRF-Token":"forged"})
        self.assertEqual(r.status_code,403)
    def test_02_end_to_end(self):
        owner=self.get("owner","/me"); renter=self.get("renter2","/me");agent=self.get("agent","/me");system=self.get("system","/me")
        unit=next(x for x in self.get("owner","/units") if x["title"]=="شوقەی دیدەنی پارک")
        uid=unit["id"]
        a=self.post("renter2",f"/units/{uid}/apply",{"kind":"application","message":"Interested"})["id"]
        self.post("agent",f"/applications/{a}/review",{"status":"Approved"})
        end=(date.today()+timedelta(days=365)).isoformat()
        t=self.get("agent","/templates")[0]
        payload={"unit_id":uid,"renter_id":renter["id"],"template_id":t["id"],"starts":date.today().isoformat(),"ends":end,"rent":"1000000","deposit":"100000","due_day":5,"terms":"Development test. Owner responsible for maintenance.","maintenance_payer":"owner"}
        kid=self.post("agent","/contracts",payload)["id"]
        self.post("agent","/contracts",payload,status=409)
        self.post("system",f"/contracts/{kid}/action",{"action":"approve"},409)
        self.post("agent",f"/contracts/{kid}/services",{"category":"Water","amount":"25000","payer":"renter"},403)
        for cat,a in [("Electricity","75000"),("Water","25000"),("Security","30000"),("Maintenance","20000")]:
            self.post("system",f"/contracts/{kid}/services",{"category":cat,"amount":a,"payer":"renter"})
        self.post("renter2",f"/contracts/{kid}/action",{"action":"approve"})
        self.post("owner",f"/contracts/{kid}/action",{"action":"approve"})
        self.post("agent",f"/contracts/{kid}/action",{"action":"activate"},409)
        self.post("agent",f"/contracts/{kid}/action",{"action":"signature","evidence":"DEMO-SIGN"})
        self.post("admin",f"/contracts/{kid}/action",{"action":"formalities","evidence":"DEMO-AUTH","legal_review":True})
        self.post("agent",f"/contracts/{kid}/action",{"action":"activate"},409)
        def pay(role, inv, ref, amount=None, verifier="admin"):
            amt=amount or str(inv["balance"]/100)
            pid=self.post(role,"/payments",{"reference":ref,"method":"Bank transfer","evidence":"DEMO RECEIPT","allocations":[{"invoice_id":inv["id"],"amount":amt}]})["id"]
            self.post(role,f"/payments/{pid}/verify",{"confirmed":True},403)
            self.post(verifier,f"/payments/{pid}/verify",{"confirmed":True})
            self.post(verifier,f"/payments/{pid}/verify",{"confirmed":True},409)
            return pid
        for i in self.get("renter2","/invoices"):
            if i["contract_id"]==kid: pay("renter2",i,"INITIAL-R-"+str(i["id"]),verifier="agent" if i["category"]=="Brokerage" else "system")
        for i in self.get("owner","/invoices"):
            if i["contract_id"]==kid and i["payer_id"]==owner["id"]: pay("owner",i,"INITIAL-O-"+str(i["id"]),verifier="agent")
        self.post("agent",f"/contracts/{kid}/action",{"action":"activate"})
        self.assertFalse(any(x["id"]==uid for x in self.runtime.get("/api/listings").json()))
        for _ in range(2): self.post("system","/bill",{"period":date.today().isoformat()[:7],"contract_id":kid})
        inv=[x for x in self.get("renter2","/invoices") if x["contract_id"]==kid and x["period"]!="initial"]
        self.assertEqual(len(inv),5);self.assertEqual(sum(x["amount"] for x in inv),115000000)
        rent=next(x for x in inv if x["category"]=="Rent")
        # Reject another renter's access to the invoice.
        self.post("renter","/payments",{"reference":"FORGED","method":"Cash","evidence":"demo","allocations":[{"invoice_id":rent["id"],"amount":"1"}]},403)
        pay("renter2",rent,"RENT-PART-ONE","400000","system")
        pay("renter2",rent,"RENT-PART-TWO","600000","system")
        for i in inv:
            if i["category"]!="Rent": pay("renter2",i,"SERVICE-"+str(i["id"]),verifier="system")
        management=[x for x in self.get("owner","/invoices") if x["contract_id"]==kid and x["category"]=="Management fee"]
        self.assertEqual(sum(x["amount"] for x in management),5000000)
        self.assertEqual(sum(x["amount"] for x in management)/100,50000)
        for i in management: pay("owner",i,"MGMT-"+str(i["id"]),verifier="system")
        # Every recorded ledger event is balanced.
        ledger=[x for x in self.get("admin","/ledger") if x["contract_id"]==kid]
        for event in {x["event"] for x in ledger}:
            rows=[x for x in ledger if x["event"]==event]
            self.assertEqual(sum(x["debit"] for x in rows),sum(x["credit"] for x in rows))
        # Manager assignment can be transferred, original commission stays intact.
        aid=self.post("owner",f"/units/{uid}/assign",{"agent_id":agent["id"],"kind":"manager","starts":date.today().isoformat(),"collection":True,"fee_basis":"collected","fee_value":"4","scope":"New manager"})["id"]
        self.post("agent",f"/assignments/{aid}/accept")
        self.assertEqual(sum(x["amount"] for x in self.get("owner","/invoices") if x["contract_id"]==kid and x["category"]=="Management fee"),5000000)
        m=self.post("renter2",f"/contracts/{kid}/maintenance",{"category":"Plumbing","description":"Leak","urgency":"Urgent"})["id"]
        self.post("system",f"/maintenance/{m}/action",{"status":"Under Review"},403)
        self.post("agent",f"/maintenance/{m}/action",{"status":"Under Review"})
        self.post("agent",f"/maintenance/{m}/action",{"status":"Awaiting Approval","estimate":"10000","contractor":"Demo contractor"})
        self.post("agent",f"/maintenance/{m}/action",{"status":"Approved"},403)
        self.post("owner",f"/maintenance/{m}/action",{"status":"Approved"})
        self.post("agent",f"/maintenance/{m}/action",{"status":"In Progress"})
        self.post("agent",f"/maintenance/{m}/action",{"status":"Completed","actual":"8000","receipt":"demo-123"})
        self.assertFalse(any(x["source"]==f"maintenance:{m}" for x in self.get("renter2","/invoices")))
        self.post("agent",f"/contracts/{kid}/action",{"action":"inspection","inspection":"move_out","evidence":"Demo condition report"})
        self.post("admin",f"/contracts/{kid}/deposit-settle",{"refund":"100000","deduction":"0","authorized":True,"evidence":"Demo refund"})
        self.post("admin",f"/contracts/{kid}/action",{"action":"terminate","legal_review":True,"evidence":"Demo close-out"})
        self.assertTrue(any(x["id"]==uid for x in self.runtime.get("/api/listings").json()))
    def test_03_localization_and_documents(self):
        shell=self.runtime.get("/")
        self.assertEqual(shell.status_code,200)
        self.assertIn('lang="ckb" dir="rtl"',shell.text)
        self.assertIn('id="root"',shell.text)
        bundle=self.runtime.get("/static/app.js")
        self.assertEqual(bundle.status_code,200)
        self.assertIn("React",bundle.text)
        self.assertIn("چوونەژوورەوە",bundle.text)
        denied=self.clients["renter"].get("/api/users")
        self.assertEqual(denied.status_code,403)
        self.assertRegex(denied.json()["detail"], r"[\u0600-\u06ff]")
        printout=self.clients["renter"].get("/api/contracts/1/print")
        self.assertEqual(printout.status_code,200)
        self.assertIn('lang="ckb" dir="rtl"',printout.text)
        self.assertIn("گرێبەستی کرێ",printout.text)
        report=self.clients["owner"].get("/api/reports/invoices.csv")
        self.assertEqual(report.status_code,200)
        self.assertIn("پسوڵە",report.text)
        unit_id=self.get("owner","/units")[0]["id"]
        content=b"%PDF-1.4\n% Test-only bytea document\n"
        owner=self.clients["owner"]
        response=owner.post("/api/documents",params={"name":"test.pdf","purpose":"ownership","unit_id":unit_id},content=content)
        self.assertEqual(response.status_code,200,response.text)
        path="/api/documents/"+str(response.json()["id"])
        self.assertEqual(owner.get(path).content,content)
        self.assertEqual(self.clients["renter2"].get(path).status_code,403)

    def test_04_exact_fee(self):
        self.assertEqual(fee(100000000,500,"percent"),5000000)

if __name__=="__main__": unittest.main()
