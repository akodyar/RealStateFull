"""Disposable schemas on real PostgreSQL; optional PGlite SQL engine for offline validation."""
import os, subprocess, threading, json, base64, uuid
from pathlib import Path
from contextlib import contextmanager
import app.db as database

class Rows(list):
    def fetchone(self): return self[0] if self else None

def encode(x):
    if isinstance(x,bytes): return {"__bytes":base64.b64encode(x).decode()}
    return x

def decode(x):
    if isinstance(x,dict) and "__bytes" in x:return base64.b64decode(x["__bytes"])
    return x

class EmbeddedEngine:
    # The embedded engine has one session; serialize entire transactions for these local tests.
    def __init__(self):
        self.process=subprocess.Popen(["node",str(Path(__file__).with_name("pglite_worker.mjs"))],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
        self.lock=threading.RLock()
    def request(self,sql,params=()):
        self.process.stdin.write(json.dumps({"sql":sql,"params":[encode(v) for v in params]})+"\n")
        self.process.stdin.flush()
        output=self.process.stdout.readline()
        if not output: raise RuntimeError("PostgreSQL embedded test process terminated.")
        result=json.loads(output)
        if not result["ok"]:
            if str(result.get("code","")).startswith("23"): raise database.DatabaseConstraintError(result["error"])
            raise RuntimeError(f"{result.get('code')} {result['error']}\\nSQL: {sql}")
        numeric={f["name"] for f in result.get("fields",[]) if f["dataTypeID"] in (20,21,23,1700)}
        return Rows([{k:int(v) if k in numeric and isinstance(v,str) and v.lstrip("-").isdigit() else decode(v) for k,v in r.items()} for r in result["rows"]])
    def connect(self):
        self.lock.acquire()
        try:self.request("BEGIN")
        except BaseException:self.lock.release();raise
        return EmbeddedConnection(self)
    def close(self):
        self.process.stdin.write('{"close":true}\n');self.process.stdin.flush();self.process.stdout.readline();self.process.stdin.close();self.process.wait(timeout=10)
        self.process.stdout.close()

class EmbeddedConnection:
    def __init__(self,engine):self.engine=engine;self.raw=self
    def execute(self,sql,params=()):
        index=0
        def placeholder(m):
            nonlocal index
            index+=1;return "$"+str(index)
        import re
        return self.engine.request(re.sub(r"\?",placeholder,sql),params)
    def executescript(self,script):
        for statement in script.split(";"):
            if statement.strip():self.execute(statement)
    def commit(self):self.execute("COMMIT")
    def rollback(self):self.execute("ROLLBACK")
    def close(self):self.engine.lock.release()

@contextmanager
def isolated_postgres():
    old_connect=database.connect
    url=os.getenv("TEST_DATABASE_URL")
    if url:
        import psycopg
        from psycopg import sql
        from psycopg.rows import dict_row
        schema="rs_test_"+uuid.uuid4().hex
        with psycopg.connect(url,autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        def connect():
            raw=psycopg.connect(url,row_factory=dict_row,options=f"-c search_path={schema}",connect_timeout=10)
            return database.Connection(raw)
        database.connect=connect
        try:yield "PostgreSQL server"
        finally:
            database.connect=old_connect
            with psycopg.connect(url,autocommit=True) as admin:
                admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    elif os.getenv("PGLITE_MODULE"):
        engine=EmbeddedEngine();database.connect=engine.connect
        try:yield "embedded PostgreSQL SQL engine"
        finally:database.connect=old_connect;engine.close()
    else:
        raise RuntimeError("Set TEST_DATABASE_URL to an isolated PostgreSQL test database, or PGLITE_MODULE for offline SQL testing.")
