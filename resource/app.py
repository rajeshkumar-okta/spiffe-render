#!/usr/bin/env python3
"""Billing demo resource server (REST + MCP) protected by Okta access tokens.

Accepts access tokens from the Okta custom authorization server CUSTOM_AS_ID (the token
your SPIFFE -> ID-JAG -> jwt-bearer chain produces). Scopes:
  mcp:read   GET /invoices, GET /invoices/{id}, GET /events (live stream), MCP read tools
  mcp:write  POST /invoices, POST /invoices/{id}/pay, MCP write tools
  mcp:delete DELETE /invoices/{id}, MCP delete_invoice tool

  GET  /                       live dashboard (paste a token; no data without one)
  GET  /health                 {"ok": true}
  GET  /whoami                 claims of the caller's token (any valid token)
  GET  /.well-known/oauth-protected-resource   RFC 9728 metadata
  POST /mcp                    MCP (JSON-RPC 2.0, Streamable HTTP, JSON responses)
"""
import json, os, queue, re, sqlite3, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
import jwt                                   # PyJWT[crypto]

def env(k, d=""):
    return re.sub(r"[ \t]+#.*$", "", os.environ.get(k, d)).strip()   # tolerate same-line .env comments

OKTA_DOMAIN  = env("OKTA_DOMAIN", "oktaforai.oktapreview.com")
OKTA_BASE    = env("OKTA_BASE", f"https://{OKTA_DOMAIN}")            # override only for tests
CUSTOM_AS_ID = env("CUSTOM_AS_ID")
ISSUER       = env("RESOURCE_ISSUER", f"https://{OKTA_DOMAIN}/oauth2/{CUSTOM_AS_ID}")
JWKS_URL     = env("RESOURCE_JWKS_URL", f"{OKTA_BASE}/oauth2/{CUSTOM_AS_ID}/v1/keys")
AUDIENCE     = env("RESOURCE_AUDIENCE", "api://mcp-resource")
PUBLIC_URL   = (env("RESOURCE_PUBLIC_URL") or env("RENDER_EXTERNAL_URL", "http://localhost:8444")).rstrip("/")  # Render sets RENDER_EXTERNAL_URL
DB_PATH      = env("RESOURCE_DB", "/data/billing.sqlite3")
AUDIT_LOG    = env("RESOURCE_AUDIT_LOG", "/data/audit.log")
PORT         = int(env("PORT") or env("RESOURCE_PORT", "8444"))  # Render sets PORT
READ, WRITE, DELETE = "mcp:read", "mcp:write", "mcp:delete"

_jwks = jwt.PyJWKClient(JWKS_URL, cache_keys=True, lifespan=300)
_db_lock = threading.Lock()
_subs, _subs_lock = [], threading.Lock()


# ------------------------------------------------------------------ data
def db():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with _db_lock, db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS invoices (id INTEGER PRIMARY KEY AUTOINCREMENT,
                     customer TEXT NOT NULL, amount REAL NOT NULL, currency TEXT NOT NULL DEFAULT 'USD',
                     status TEXT NOT NULL DEFAULT 'open', created_by TEXT, created_at TEXT, updated_at TEXT)""")
        if not c.execute("SELECT 1 FROM invoices LIMIT 1").fetchone():
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            for cu, amt, st in [("Acme Corp", 1200.00, "open"), ("Globex", 349.99, "paid"),
                                ("Initech", 89.50, "open"), ("Umbrella", 5400.00, "overdue"),
                                ("Stark Industries", 15000.00, "open")]:
                c.execute("INSERT INTO invoices (customer,amount,status,created_by,created_at,updated_at) "
                          "VALUES (?,?,?,?,?,?)", (cu, amt, st, "seed", now, now))

def rows(sql, args=()):
    with _db_lock, db() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]

def list_invoices(status=None):
    return rows("SELECT * FROM invoices WHERE status=? ORDER BY id", (status,)) if status \
        else rows("SELECT * FROM invoices ORDER BY id")

def get_invoice(i):
    r = rows("SELECT * FROM invoices WHERE id=?", (i,))
    return r[0] if r else None

def create_invoice(customer, amount, currency, who):
    if not isinstance(customer, str) or not customer.strip() or len(customer) > 100:
        raise ValueError("customer is required (max 100 chars)")
    try:
        amount = round(float(amount), 2)
    except (TypeError, ValueError):
        raise ValueError("amount must be a number")
    if not 0 < amount < 10_000_000:
        raise ValueError("amount must be between 0 and 10,000,000")
    currency = (currency or "USD").upper()[:3]
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with _db_lock, db() as c:
        cur = c.execute("INSERT INTO invoices (customer,amount,currency,status,created_by,created_at,updated_at) "
                        "VALUES (?,?,?,?,?,?,?)", (customer.strip(), amount, currency, "open", who, now, now))
        i = cur.lastrowid
    inv = get_invoice(i); publish("created", inv); return inv

def pay_invoice(i, who):
    if not get_invoice(i):
        return None
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with _db_lock, db() as c:
        c.execute("UPDATE invoices SET status='paid', updated_at=? WHERE id=?", (now, i))
    inv = get_invoice(i); publish("paid", inv, who); return inv

def delete_invoice(i, who):
    inv = get_invoice(i)
    if not inv:
        return None
    with _db_lock, db() as c:
        c.execute("DELETE FROM invoices WHERE id=?", (i,))
    publish("deleted", inv, who); return inv


# ------------------------------------------------------------------ live events (SSE)
def publish(kind, inv, who=None):
    msg = json.dumps({"event": kind, "invoice": inv, "by": who or inv.get("created_by"),
                      "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    with _subs_lock:
        for q in list(_subs):
            q.put(msg)


# ------------------------------------------------------------------ auth
class AuthError(Exception):
    def __init__(self, code, error, desc, scope=None):
        super().__init__(desc); self.code, self.error, self.desc, self.scope = code, error, desc, scope

def verify(token):
    if not token:
        raise AuthError(401, "invalid_token", "missing bearer token")
    try:
        key = _jwks.get_signing_key_from_jwt(token).key
        c = jwt.decode(token, key, algorithms=["RS256"], audience=AUDIENCE, issuer=ISSUER,
                       options={"require": ["exp", "iat", "iss", "aud"]}, leeway=30)
    except jwt.ExpiredSignatureError:
        raise AuthError(401, "invalid_token", "token expired")
    except jwt.InvalidAudienceError:
        raise AuthError(401, "invalid_token", f"wrong audience (expected {AUDIENCE})")
    except jwt.InvalidIssuerError:
        raise AuthError(401, "invalid_token", f"wrong issuer (expected {ISSUER})")
    except Exception as e:
        raise AuthError(401, "invalid_token", f"token rejected: {e}")
    c["_scopes"] = set(c.get("scp") or (c.get("scope") or "").split())
    return c

def need(c, scope):
    if scope not in c["_scopes"]:
        raise AuthError(403, "insufficient_scope", f"this needs scope {scope}; token has {sorted(c['_scopes'])}", scope)

def caller(c):
    return c.get("sub") or c.get("cid") or "unknown"

def audit(**kv):
    kv["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        with open(AUDIT_LOG, "a") as f:
            f.write(json.dumps(kv) + "\n")      # never log the token
    except OSError:
        pass


# ------------------------------------------------------------------ MCP
TOOLS = [
    {"name": "list_invoices", "description": "List invoices, optionally filtered by status (open, paid, overdue). Needs mcp:read.",
     "inputSchema": {"type": "object", "properties": {"status": {"type": "string", "enum": ["open", "paid", "overdue"]}}}},
    {"name": "get_invoice", "description": "Get one invoice by id. Needs mcp:read.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}},
    {"name": "create_invoice", "description": "Create an invoice. Needs mcp:write.",
     "inputSchema": {"type": "object", "properties": {"customer": {"type": "string"}, "amount": {"type": "number"},
                     "currency": {"type": "string", "default": "USD"}}, "required": ["customer", "amount"]}},
    {"name": "pay_invoice", "description": "Mark an invoice as paid. Needs mcp:write.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}},
    {"name": "delete_invoice", "description": "Delete an invoice. Needs mcp:delete.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]}},
]
TOOL_SCOPE = {"list_invoices": READ, "get_invoice": READ, "create_invoice": WRITE, "pay_invoice": WRITE,
              "delete_invoice": DELETE}

def mcp_call(c, name, a):
    need(c, TOOL_SCOPE[name])
    who = caller(c)
    if name == "list_invoices":   return list_invoices(a.get("status"))
    if name == "get_invoice":     return get_invoice(int(a["id"])) or {"error": "not found"}
    if name == "create_invoice":  return create_invoice(a.get("customer"), a.get("amount"), a.get("currency"), who)
    if name == "pay_invoice":     return pay_invoice(int(a["id"]), who) or {"error": "not found"}
    if name == "delete_invoice":  return delete_invoice(int(a["id"]), who) or {"error": "not found"}

def mcp(c, req):
    rid, method, p = req.get("id"), req.get("method", ""), req.get("params") or {}
    ok = lambda result: {"jsonrpc": "2.0", "id": rid, "result": result}
    if method == "initialize":
        return ok({"protocolVersion": p.get("protocolVersion", "2025-06-18"),
                   "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": "billing-demo", "version": "1.0.0"}})
    if method.startswith("notifications/"):
        return None
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        name = p.get("name")
        if name not in TOOL_SCOPE:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"unknown tool {name}"}}
        try:
            data = mcp_call(c, name, p.get("arguments") or {})
            audit(caller=caller(c), action=f"mcp:{name}", ok=True)
            return ok({"content": [{"type": "text", "text": json.dumps(data, indent=2)}], "structuredContent": {"result": data}})
        except AuthError as e:
            audit(caller=caller(c), action=f"mcp:{name}", ok=False, error=e.error)
            return ok({"content": [{"type": "text", "text": f"{e.error}: {e.desc}"}], "isError": True})
        except (ValueError, KeyError) as e:
            return ok({"content": [{"type": "text", "text": f"bad input: {e}"}], "isError": True})
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method not found: {method}"}}


# ------------------------------------------------------------------ HTTP
DASHBOARD = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard.html"), "rb").read()

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, code, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else json.dumps(body, indent=2).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(data)

    def _auth_fail(self, e):
        hdr = (f'Bearer error="{e.error}", error_description="{e.desc}", '
               f'resource_metadata="{PUBLIC_URL}/.well-known/oauth-protected-resource"')
        if e.scope:
            hdr += f', scope="{e.scope}"'
        self._send(e.code, {"error": e.error, "error_description": e.desc}, extra={"WWW-Authenticate": hdr})

    def _token(self):
        h = self.headers.get("Authorization", "")
        if h.startswith("Bearer "):
            return h[7:].strip()
        if urlparse(self.path).path == "/events":                 # EventSource can't send headers
            return (parse_qs(urlparse(self.path).query).get("access_token") or [""])[0]
        return ""

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def _route(self, method):
        u = urlparse(self.path); path = u.path.rstrip("/") or "/"
        if method == "GET" and path == "/":
            return self._send(200, DASHBOARD, "text/html; charset=utf-8")
        if method == "GET" and path == "/health":
            return self._send(200, {"ok": True})
        if method == "GET" and path == "/.well-known/oauth-protected-resource":
            return self._send(200, {"resource": PUBLIC_URL, "authorization_servers": [ISSUER],
                                    "scopes_supported": [READ, WRITE, DELETE], "bearer_methods_supported": ["header"]})
        try:
            c = verify(self._token())
            who = caller(c)
            if method == "GET" and path == "/whoami":
                return self._send(200, {k: v for k, v in c.items() if not k.startswith("_")} | {"scopes": sorted(c["_scopes"])})
            if method == "GET" and path == "/events":
                need(c, READ); return self._stream(who)
            if method == "POST" and path == "/mcp":
                req = self._body()
                batch = req if isinstance(req, list) else [req]
                out = [r for r in (mcp(c, x) for x in batch) if r is not None]
                if not out:
                    return self._send(202, b"", "application/json")
                return self._send(200, out if isinstance(req, list) else out[0])
            if path == "/invoices":
                if method == "GET":
                    need(c, READ); audit(caller=who, action="list")
                    return self._send(200, {"invoices": list_invoices((parse_qs(u.query).get("status") or [None])[0])})
                if method == "POST":
                    need(c, WRITE); b = self._body()
                    inv = create_invoice(b.get("customer"), b.get("amount"), b.get("currency"), who)
                    audit(caller=who, action="create", id=inv["id"]); return self._send(201, inv)
            m = re.fullmatch(r"/invoices/(\d+)(/pay)?", path)
            if m:
                i = int(m.group(1))
                if method == "GET" and not m.group(2):
                    need(c, READ); inv = get_invoice(i)
                elif method == "POST" and m.group(2):
                    need(c, WRITE); inv = pay_invoice(i, who); audit(caller=who, action="pay", id=i)
                elif method == "DELETE" and not m.group(2):
                    need(c, DELETE); inv = delete_invoice(i, who); audit(caller=who, action="delete", id=i)
                else:
                    return self._send(405, {"error": "method not allowed"})
                return self._send(200, inv) if inv else self._send(404, {"error": "invoice not found"})
            return self._send(404, {"error": "not found"})
        except AuthError as e:
            audit(path=path, method=method, denied=e.error)
            return self._auth_fail(e)
        except (ValueError, json.JSONDecodeError) as e:
            return self._send(400, {"error": "bad_request", "error_description": str(e)})

    def _stream(self, who):
        q = queue.Queue()
        with _subs_lock:
            _subs.append(q)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no"); self.end_headers()
        try:
            self.wfile.write(b": connected\n\n"); self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=15); self.wfile.write(f"data: {msg}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": keep-alive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with _subs_lock:
                _subs.remove(q)
            self.close_connection = True

    def do_GET(self):    self._route("GET")
    def do_POST(self):   self._route("POST")
    def do_DELETE(self): self._route("DELETE")
    def log_message(self, *a): pass


if __name__ == "__main__":
    if not CUSTOM_AS_ID:
        raise SystemExit("CUSTOM_AS_ID is required")
    init_db()
    print(f"billing resource on :{PORT}  issuer={ISSUER}  audience={AUDIENCE}", flush=True)
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H); srv.daemon_threads = True; srv.serve_forever()
