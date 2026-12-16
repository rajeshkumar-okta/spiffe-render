#!/usr/bin/env python3
"""SVID Broker: an HTTPS endpoint that mints JWT-SVIDs and registers SPIFFE IDs (dev/demo).

Runs on the SPIRE *server* host (it needs the server admin socket).

  POST /svid      {"agent": "billing", "audience": "https://...", "issuer": "<optional, checked>"} -> {"svid": "<jwt>", ...}
                  audience is REQUIRED (an https URL: the Okta AS the SVID is sent to). Optional env
                  ALLOWED_AUDIENCES (comma-separated) restricts it; unset = any https URL.
                  Authorization: Bearer <static API key> (env SVID_API_KEY; comma-separate several keys to rotate).
                  Any key holder may get SVIDs for any registered agent. Unset key -> /svid is disabled (503).
  POST /register  {"agent": "billing", "group": "spiffe-agent-billing"}  (Okta access token, admin group only)
                  -> spiffe://<td>/agent/billing ; the group is stored as selector broker:group:<group>
  GET  /entries                                                       (Okta access token, admin group only)
  GET  /health
  GET  /jwks.json   public JWT-SVID signing keys (no auth) - point Okta's agent JWKS URL here

Standard library only. On Render, HTTPS is terminated by Render in front of $PORT.
"""
import base64, hashlib, hmac, json, os, re, subprocess, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ================================= CONFIG ===================================================
# Tolerate .env mistakes: drop a trailing "  # comment" (space/tab before #) and stray whitespace.
def _clean_env():
    for k in ("BROKER_PORT", "SPIRE_SERVER_BIN", "SPIRE_SERVER_SOCKET", "TRUST_DOMAIN", "PARENT_ID", "SVID_TTL",
              "OKTA_DOMAIN", "OKTA_BASE", "BROKER_AS_ID", "INTROSPECT_CLIENT_ID", "INTROSPECT_CLIENT_SECRET",
              "ADMIN_GROUP", "REQUIRED_SCOPE", "CUSTOM_AS_ID", "AUDIT_LOG", "SVID_API_KEY", "ALLOWED_AUDIENCES"):
        if k in os.environ:
            os.environ[k] = re.sub(r"[ \t]+#.*$", "", os.environ[k]).strip()
_clean_env()

LISTEN_PORT     = int(os.environ.get("PORT") or os.environ.get("BROKER_PORT", "8443"))  # Render sets PORT
SERVER_BIN      = os.environ.get("SPIRE_SERVER_BIN", "spire-server")
SERVER_SOCKET   = os.environ.get("SPIRE_SERVER_SOCKET", "/tmp/spire-server/private/api.sock")
TRUST_DOMAIN    = os.environ.get("TRUST_DOMAIN", "render.erkumar.us")
AGENT_PREFIX    = f"spiffe://{TRUST_DOMAIN}/agent/"         # broker only touches IDs under here
PARENT_ID       = os.environ.get("PARENT_ID", f"spiffe://{TRUST_DOMAIN}/broker")
SVID_TTL        = os.environ.get("SVID_TTL", "300s")
OKTA_DOMAIN     = os.environ.get("OKTA_DOMAIN", "oktaforai.oktapreview.com")
OKTA_BASE       = os.environ.get("OKTA_BASE", f"https://{OKTA_DOMAIN}")  # override only for tests
OKTA_AS_ID      = os.environ.get("BROKER_AS_ID", "default")  # AS that issues broker tokens
INTROSPECT_ID   = os.environ["INTROSPECT_CLIENT_ID"]         # confidential client for introspection
INTROSPECT_SEC  = os.environ["INTROSPECT_CLIENT_SECRET"]
ADMIN_GROUP     = os.environ.get("ADMIN_GROUP", "spiffe-admins")
REQUIRED_SCOPE  = os.environ.get("REQUIRED_SCOPE", "svid:request")
# audience is supplied by the caller on every POST /svid. Optional ALLOWED_AUDIENCES (comma-separated) restricts it;
# unset = any https URL is accepted (the SVID is only valid for the audience it was minted for).
ALLOWED_AUDS    = {a.strip().rstrip("/") for a in os.environ.get("ALLOWED_AUDIENCES", "").split(",") if a.strip()}
AUD_RE          = re.compile(r"^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~%!$&'()*+,;=:@/-]*)?$")
AUDIT_LOG       = os.environ.get("AUDIT_LOG", "/var/lib/spire/logs/audit.log")
SVID_API_KEYS   = [k.strip() for k in os.environ.get("SVID_API_KEY", "").split(",") if k.strip()]  # static keys for POST /svid
# ============================================================================================

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")


def audit(**kv):
    kv["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(AUDIT_LOG, "a") as f:
        f.write(json.dumps(kv) + "\n")       # never log the SVID itself


def introspect(token):
    url = f"{OKTA_BASE}/oauth2/{OKTA_AS_ID}/v1/introspect"
    basic = base64.b64encode(f"{INTROSPECT_ID}:{INTROSPECT_SEC}".encode()).decode()
    req = urllib.request.Request(url, urllib.parse.urlencode(
        {"token": token, "token_type_hint": "access_token"}).encode(),
        {"Authorization": f"Basic {basic}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        c = json.load(r)
    if not c.get("active"):
        return None
    if REQUIRED_SCOPE and REQUIRED_SCOPE not in (c.get("scope") or "").split():
        return None
    return c


def is_admin(c):
    return ADMIN_GROUP in (c.get("groups") or [])


def spire(*args):
    r = subprocess.run([SERVER_BIN, *args, "-socketPath", SERVER_SOCKET],
                       capture_output=True, text=True, timeout=15)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip())
    return r.stdout


def entry_exists(spiffe_id):
    return "Entry ID" in spire("entry", "show", "-spiffeID", spiffe_id)


def entry_group(spiffe_id):
    """Okta group allowed to use this agent (stored as selector broker:group:<name>), or None."""
    m = re.search(r"broker:group:([A-Za-z0-9._-]+)", spire("entry", "show", "-spiffeID", spiffe_id))
    return m.group(1) if m else None


_jwks_cache = {"at": 0, "body": None}


def jwks():
    """Public JWT signing keys from the SPIRE bundle, cached 60s so key rotation is picked up."""
    if time.time() - _jwks_cache["at"] > 60:
        b = json.loads(spire("bundle", "show", "-format", "spiffe"))
        keys = [k for k in b.get("keys", []) if k.get("use") == "jwt-svid"]
        _jwks_cache.update(at=time.time(), body={"keys": keys})
    return _jwks_cache["body"]


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _auth(self):
        h = self.headers.get("Authorization", "")
        if not h.startswith("Bearer "):
            self._send(401, {"error": "missing bearer token"}); return None
        try:
            c = introspect(h[7:])
        except Exception as e:
            self._send(502, {"error": f"introspection failed: {e}"}); return None
        if not c:
            self._send(401, {"error": f"token inactive or missing scope {REQUIRED_SCOPE}"}); return None
        return c

    def _api_key(self):
        """POST /svid auth: static API key in 'Authorization: Bearer <key>'. Returns a caller label or None."""
        if not SVID_API_KEYS:
            self._send(503, {"error": "SVID_API_KEY is not configured on the broker"}); return None
        h = self.headers.get("Authorization", "")
        key = h[7:].strip() if h.startswith("Bearer ") else ""
        if key and any(hmac.compare_digest(key.encode(), k.encode()) for k in SVID_API_KEYS):
            return {"sub": "api-key:" + hashlib.sha256(key.encode()).hexdigest()[:8], "api_key": True}
        self._send(401, {"error": "missing or invalid API key"}); return None

    def _body(self):
        n = int(self.headers.get("Content-Length", "0") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n < 65536 else {}

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"ok": True})
        if self.path == "/jwks.json":
            return self._send(200, jwks())
        c = self._auth()
        if not c:
            return
        if self.path == "/entries":
            if not is_admin(c):
                return self._send(403, {"error": "admin only"})
            return self._send(200, {"entries": spire("entry", "show")})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        c = self._api_key() if self.path == "/svid" else self._auth()
        if not c:
            return
        try:
            b = self._body()
            if self.path == "/svid":
                return self._mint(c, b)
            if self.path == "/register":
                return self._register(c, b)
            self._send(404, {"error": "not found"})
        except Exception as e:
            audit(caller=c.get("sub"), path=self.path, error=str(e))
            self._send(400, {"error": str(e)})

    def _mint(self, c, b):
        agent = b.get("agent", "")
        sid = b.get("spiffe_id") or AGENT_PREFIX + agent
        aud = (b.get("audience") or "").strip()
        if not sid.startswith(AGENT_PREFIX):
            return self._send(403, {"error": f"broker only serves IDs under {AGENT_PREFIX}"})
        if not aud:
            return self._send(400, {"error": "audience is required: the Okta token endpoint's issuer the SVID will be sent to, "
                                    "e.g. https://<okta-domain> (org AS) or https://<okta-domain>/oauth2/<authServerId>"})
        if len(aud) > 512 or not AUD_RE.match(aud):
            return self._send(400, {"error": f"audience must be an https URL (got {aud[:100]!r})"})
        if ALLOWED_AUDS and aud.rstrip("/") not in ALLOWED_AUDS:
            return self._send(400, {"error": f"audience must be one of {sorted(ALLOWED_AUDS)}"})
        if not entry_exists(sid):
            return self._send(404, {"error": f"{sid} is not registered; ask an admin to POST /register"})
        group = entry_group(sid)
        if not c.get("api_key") and not is_admin(c) and (not group or group not in (c.get("groups") or [])):
            audit(caller=c.get("sub"), action="mint-denied", spiffe_id=sid, group=group)
            return self._send(403, {"error": f"you are not in group {group!r} allowed for {sid}"})
        out = spire("jwt", "mint", "-spiffeID", sid, "-audience", aud, "-ttl", SVID_TTL)
        svid = out.strip().splitlines()[-1].strip()
        seg = svid.split(".")[1]; claims = json.loads(base64.urlsafe_b64decode(seg + "=" * (-len(seg) % 4)))
        got_iss = claims.get("iss")
        want_iss = b.get("issuer")   # optional input: caller states the issuer it expects in the SVID
        if want_iss and want_iss != got_iss:
            audit(caller=c.get("sub"), action="mint-issuer-mismatch", spiffe_id=sid, want=want_iss, got=got_iss)
            return self._send(409, {"error": f"SPIRE issued iss={got_iss!r}, you asked for {want_iss!r}. "
                                    "The issuer is set by the SPIRE server (jwt_issuer in server.conf); "
                                    "omit 'issuer' or ask an admin to set it."})
        audit(caller=c.get("sub"), action="mint", spiffe_id=sid, group=group, audience=aud, iss=got_iss)
        self._send(200, {"svid": svid, "spiffe_id": sid, "audience": aud, "issuer": got_iss, "ttl": SVID_TTL})

    def _register(self, c, b):
        agent, group = b.get("agent", ""), b.get("group", "")
        if not ID_RE.match(agent):
            return self._send(400, {"error": "agent must match [a-z0-9._-], max 63 chars"})
        if not is_admin(c):
            return self._send(403, {"error": "registration requires the admin group"})
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", group):
            return self._send(400, {"error": "group is required (Okta group name, e.g. spiffe-agent-billing)"})
        sid = AGENT_PREFIX + agent
        if entry_exists(sid):
            return self._send(200, {"spiffe_id": sid, "group": entry_group(sid), "status": "already registered"})
        spire("entry", "create", "-spiffeID", sid, "-parentID", PARENT_ID,
              "-jwtSVIDTTL", str(int(SVID_TTL.rstrip("s"))),
              "-selector", f"broker:agent:{agent}", "-selector", f"broker:group:{group}")
        audit(caller=c.get("sub"), action="register", spiffe_id=sid, group=group)
        self._send(201, {"spiffe_id": sid, "group": group, "status": "registered"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"SVID broker on :{LISTEN_PORT}  (Render terminates TLS)")
    ThreadingHTTPServer(("0.0.0.0", LISTEN_PORT), Handler).serve_forever()
