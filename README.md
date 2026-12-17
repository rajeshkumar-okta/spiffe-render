# SPIRE Server + SVID Broker + Billing Resource on Render (Okta `oktaforai`)

A step-by-step guide that assumes no prior experience. Do the parts **in this order**. Each step says what to do, what you should see (✅), and what to do if it doesn't work (❗).

| Order | Part | What you get at the end |
|---|---|---|
| 1 | Understand the pieces and your values | You know what each name means |
| 2 | **Okta, round 1**: groups, auth servers, apps (✅ created, see `docs/OKTA-SETUP-LOG.md`) | The IDs Render needs |
| 3 | Put this folder in its own GitHub repo | Render can read the code |
| 4 | **Deploy on Render (Blueprint)** | ✅ Two services running |
| 5 | **Okta, round 2**: trust domain + AI agent | Okta trusts the Render badges |
| 6 | Register an agent and test the full chain | A developer can get SVIDs and access tokens |
| 7 | Billing resource demo (`mcp:read` / `mcp:write` / `mcp:delete`) | ✅ Read and write data, live dashboard |
| 8 | Lock it down | Safe to leave running |
| 9 | Reference: everyday tasks, troubleshooting, custom domain, cost, files | Reference |
| 10 | Architecture and sequence diagrams | A picture of how it fits together |

Time needed: about **1 hour** the first time.

---

## Part 1: The pieces and your values

### 1.1 What each piece does (security-desk picture)

- **SPIRE server**: the security desk. It prints short-lived **ID badges** (called **SVIDs**) for programs. Each badge lasts 5 minutes.
- **SVID broker**: the receptionist. A program shows the **broker API key**; the receptionist hands over a fresh badge for a registered agent. Admins use their **Okta login** to register agents.
- **Okta** (`oktaforai.oktapreview.com`): the HR system. It knows who is a developer or an admin, and it accepts the badges as proof when a program asks for an access token.
- **Billing resource**: a small invoice service the final access token is used against.
- **Render**: the hosting company. It runs the containers and gives each one a public HTTPS address. No DNS, tunnel or router setup is needed.

On Render, the **SPIRE server and the broker run together in one container** (service `svid-broker-render`), because the broker talks to SPIRE through a private file (socket) that can't be shared between Render services.

### 1.2 Words you will see

| Word | Plain meaning |
|---|---|
| **Render service** | One running container with its own web address. You will have two. |
| **Blueprint** | The file `render.yaml`. It tells Render what to create, so you don't click everything by hand. |
| **Persistent disk** | Storage that survives restarts and redeploys. SPIRE's signing keys and the billing data live there. |
| **Environment group** | A named list of settings (`spiffe-render`) shared by both services. |
| **Trust domain** | The "company name" printed on every badge: **`render.erkumar.us`**. It's only a name inside the badge; **no DNS record is needed**. |
| **SPIFFE ID** | The full name on a badge, e.g. `spiffe://render.erkumar.us/agent/billing`. |
| **SVID** | The badge itself, a short signed code (a JWT). |
| **Broker API key** | A long secret string (`SVID_API_KEY`) that lets a program ask the broker for badges (`POST /svid`). Anyone with it can get badges for every registered agent, so treat it like a password. |
| **JWKS / bundle URL** | The public "badge checker" keys. Okta downloads them from `https://svid-broker-render.onrender.com/jwks.json`. |

### 1.3 Your values (fill in the blanks as you go)

| What | Value | Where it comes from |
|---|---|---|
| Okta tenant | `oktaforai.oktapreview.com` | Fixed |
| Trust domain | `render.erkumar.us` | `render.yaml` |
| `BROKER_AS_ID` | `aus17dos427YxnQ5L1d8` | Step 2.2 (created) |
| `INTROSPECT_CLIENT_ID` | `0oa17dov1qjlTbRTs1d8` | Step 2.3 (created) |
| `INTROSPECT_CLIENT_SECRET` | stored in `~/.okta/render-secrets.env` on your Mac; **never paste it into this document or git** | Step 2.3 (created) |
| `CUSTOM_AS_ID` | `aus17dostidprAfbd1d8` | Step 2.4 (created) |
| Broker API key (`SVID_API_KEY`) | stored in `~/.okta/render-secrets.env`; **never paste it into this document or git** | Step 4.2 |
| Login app Client ID / secret | `0oa17dov3zd9vCFaE1d8` / in `~/.okta/render-secrets.env` | Step 2.5 (created; secret goes only into Postman) |
| Broker address | `https://svid-broker-render.onrender.com` | Step 4.3 (write the real one) |
| Billing address | `https://mcp-resource-render.onrender.com` | Step 4.3 (write the real one) |
| AI agent Client ID | `wlp1792c49uvt003G1d8` (existing agent reused; see `docs/OKTA-SETUP-LOG.md` 3.7) | Step 5.2 |

❗ If a service name is already taken on Render, Render adds letters to the address (e.g. `svid-broker-render-ab12.onrender.com`). Use **your real address** everywhere this guide shows `svid-broker-render.onrender.com` or `mcp-resource-render.onrender.com`.

### 1.4 Before you start, tick each one
- [ ] A **GitHub** account (Render deploys from Git).
- [ ] A **Render** account (https://render.com) with a payment card. Disks need the paid **Starter** plan (9.4).
- [ ] Okta super-admin access to `https://oktaforai-admin.oktapreview.com`, with **AI Agents** (Okta for AI Agents) enabled.
- [ ] Postman installed.

---

## Part 2: Okta, round 1 (groups, auth servers, apps)

Sign in to **https://oktaforai-admin.oktapreview.com**. You create **these Okta components** in this part and in Part 5:

| # | Component | Type | Name | Step |
|---|---|---|---|---|
| 1 | Admin group | Group | `spiffe-render-admins` | 2.1 |
| 2 | Agent users group | Group | `spiffe-render-agent-billing` | 2.1 |
| 3 | Broker auth server | Authorization server | `render-svid-broker` | 2.2 |
| 4 | Introspection app | API Services app | `render-svid-broker-introspect` | 2.3 |
| 5 | Resource auth server | Authorization server | `render-mcp-resource` | 2.4 |
| 6 | Login app | OIDC Web app | `render-svid-broker-login` | 2.5 |
| 7 | Trust domain | SPIFFE provider | `render.erkumar.us` | 5.1 |
| 8 | AI agent | AI agent + SPIFFE credential | `render-billing` | 5.2 |

Components 1–6 were created by API on 2026-12-16; their IDs are in table 1.3, and every call, result and fix is in [`docs/OKTA-SETUP-LOG.md`](docs/OKTA-SETUP-LOG.md). The steps below show the same settings in the Admin Console so you can check them or recreate them by hand.

### Step 2.1: Groups
1. **Directory → Groups → Add group** → `spiffe-render-admins` → **Save**. Open it → **Assign people** → add yourself.
2. **Add group** → `spiffe-render-agent-billing` → **Save**. Add everyone who may use the `billing` agent.

Current members: `spiffe-render-admins` = `rajesh.kumar@okta.com`; `spiffe-render-agent-billing` = `rajesh.kumar@okta.com`, `oktaforai@atko.email` (normal user).

Both names **must start with `spiffe`**, because the `groups` claim (2.2) only sends groups starting with `spiffe`.

### Step 2.2: The broker's authorization server (gives `BROKER_AS_ID`)
This server issues the login token people show **to the broker**.
1. **Security → API → Authorization Servers → Add Authorization Server**: Name `render-svid-broker`, Audience `api://render-svid-broker` → **Save**.
2. Copy its **ID** (the part after `/oauth2/` in the Issuer URI). This is **`BROKER_AS_ID`**.
3. **Scopes** → **Add Scope** → `svid:request` → **Create**.
4. **Claims** → **Add Claim**: Name `groups`, Token type **Access Token**, Value type **Groups**, Filter **Starts with** `spiffe` → **Create**.
5. **Access Policies** → **Add Policy**: name `Developers`, assign to **All clients** → **Create Policy** → **Add Rule** `Allow svid`, grant type **Authorization Code**, scopes `openid` and `svid:request` → **Create Rule**.

### Step 2.3: The "checker" app the broker uses (gives `INTROSPECT_CLIENT_ID` / `_SECRET`)
1. **Applications → Applications → Create App Integration → API Services → Next**.
2. Name `render-svid-broker-introspect` → **Save**.
3. Copy the **Client ID** and **Client secret**.
   🔒 The secret goes **only** into Render (Step 4.2). Never paste it into documents, chat or git.

### Step 2.4: The resource authorization server (gives `CUSTOM_AS_ID`)
This is the server the AI agent gets its **final** access token from, and the one the billing resource checks.
1. **Security → API → Authorization Servers → Add Authorization Server**: Name `render-mcp-resource`, Audience `api://render-mcp-resource` → **Save**.
   The Audience must equal `RESOURCE_AUDIENCE` in `render.yaml` (`api://render-mcp-resource`).
2. Copy its **ID**. This is **`CUSTOM_AS_ID`** (different from `BROKER_AS_ID`).
3. **Scopes** → add three scopes: `mcp:read`, `mcp:write`, `mcp:delete`.
4. **Access Policies** → **Add Policy** `AI agents`, assign to **All clients** → **Add Rule** `Allow agent`: grant type **JWT Bearer** (*Token Exchange / ID-JAG*), scopes `mcp:read`, `mcp:write`, `mcp:delete` → **Create Rule**.
   (After Step 5.2 you can narrow the policy to the `render-billing` agent.)

| | `BROKER_AS_ID` (2.2) | `CUSTOM_AS_ID` (2.4) |
|---|---|---|
| Okta server name | `render-svid-broker` | `render-mcp-resource` |
| Who uses its tokens | The broker, to check a person | The billing resource |
| Scopes | `svid:request` | `mcp:read`, `mcp:write`, `mcp:delete` |

### Step 2.5: Login app for Postman (to get broker tokens)
1. **Applications → Create App Integration → OIDC - OpenID Connect → Web Application → Next**.

| Field | Enter |
|---|---|
| App name | `render-svid-broker-login` |
| Grant type | **Authorization Code** |
| Sign-in redirect URIs | `https://oauth.pstmn.io/v1/callback` |
| Assignments | **Limit access to selected groups** → `spiffe-render-admins`, `spiffe-render-agent-billing` |

2. **Save**. Copy the **Client ID** and **Client secret** (keep the secret in Postman only).

---

## Part 3: Put this folder in its own GitHub repo

Render reads `render.yaml` from the **top** of a repo, so this folder becomes a repo by itself.

### Step 3.1: Check no secrets will be uploaded
```
cd "/Users/rajesh.kumar/Documents/AI/RajeshGithub/O4AA-All-Agentic-Flows_Raj/nas-dxp4800 Render"
cat .gitignore
```
✅ It lists `.env` and `env.txt`.

### Step 3.2: Create the repo
1. On GitHub: **New repository**, name `spiffe-render`, **Private**, **Create repository** (no README).
2. In the terminal (same folder):
```
git init -b main
git add .
git status
```
✅ `env.txt` and `.env` are **not** in the list. ❗ If they are, stop and fix `.gitignore`.
```
git commit -m "SPIRE broker + billing resource for Render"
git remote add origin https://github.com/<your-user>/spiffe-render.git
git push -u origin main
```

---

## Part 4: Deploy on Render (Blueprint)

### Step 4.1: Start the Blueprint
1. Render dashboard → **New → Blueprint** → connect GitHub if asked → pick `spiffe-render`.
2. Render lists: services `svid-broker-render` and `mcp-resource-render`, disks `spire-data` and `mcp-data`, environment group `spiffe-render`.

### Step 4.2: Fill in the Okta values
Render asks for the values that aren't in the file:

| Service | Setting | Value |
|---|---|---|
| `svid-broker-render` | `CUSTOM_AS_ID` | Step 2.4 |
| `svid-broker-render` | `BROKER_AS_ID` | Step 2.2 |
| `svid-broker-render` | `INTROSPECT_CLIENT_ID` | Step 2.3 |
| `svid-broker-render` | `INTROSPECT_CLIENT_SECRET` | Step 2.3 |
| `svid-broker-render` | `SVID_API_KEY` | A new random secret, e.g. `sk_svid_` + output of `openssl rand -hex 32`. Callers of `/svid` send it as `Authorization: Bearer <key>` |
| `mcp-resource-render` | `CUSTOM_AS_ID` | Step 2.4 (same value) |

Click **Apply**.

### Step 4.3: Wait for the build and check
Each service builds (2–4 minutes) and shows **Live**.
- `svid-broker-render` → **Logs**: ✅ `spire-server healthy (trust domain render.erkumar.us)` then `SVID broker on :10000`.
- `mcp-resource-render` → **Logs**: ✅ `billing resource on :10000  issuer=https://oktaforai.oktapreview.com/oauth2/aus...`.
- Write each service's address (top of its page) into table 1.3.

From any computer:
```
curl -s https://svid-broker-render.onrender.com/health; echo
curl -s https://svid-broker-render.onrender.com/jwks.json; echo
curl -s https://mcp-resource-render.onrender.com/health; echo
```
✅ `{"ok": true}`, then `{"keys":[{"use":"jwt-svid", ...}]}`, then `{"ok": true}`.
❗ Problems: see 9.2.

---

## Part 5: Okta, round 2 (trust domain + AI agent)

These need the broker's address from Part 4.

### Step 5.1: Tell Okta to trust `render.erkumar.us`
1. Open `https://svid-broker-render.onrender.com/jwks.json` in a browser. ✅ You see `{"keys":[...]}`. Okta must be able to read this.
2. **Security → Identity Providers → SPIFFE providers** tab → **Add trust domain**:

| Field | Enter |
|---|---|
| Trust domain | `render.erkumar.us` (no `spiffe://`, no slash) |
| Bundle URL | `https://svid-broker-render.onrender.com/jwks.json` (replace the `https://` already in the box; don't type it twice) |

3. **Add**. ✅ `render.erkumar.us` is listed under *Trust domains*.
- Okta downloads this URL on every token request, so it must stay public.
- When SPIRE rotates its signing key, the URL shows the new key automatically. Nothing to update in Okta.

### Step 5.2: The AI agent and its SPIFFE credential
Okta ties **one exact SPIFFE ID** to each agent credential (no wildcards), so it's one Okta AI agent per broker agent.
1. **Directory → AI Agents → Register agent**, name `render-billing`.
2. Open it → **Credentials → Add → SPIFFE credential (JWT-SVID)**:
   - **SPIFFE ID:** `spiffe://render.erkumar.us/agent/billing`
   - **Activate**. Copy the **Client ID** (`wlp…`) into table 1.3.
3. **Connections / Managed connection** → connect to **`render-mcp-resource`** (2.4) with scopes `mcp:read`, `mcp:write`, `mcp:delete`.
4. Add sign-in redirect URI `https://oauth.pstmn.io/v1/callback`, assign your test user (or `spiffe-render-agent-billing`), **Save**.

---

## Part 6: Register an agent and test the full chain (admin)

**What happens here, in plain words:**
1. You prove to the broker that you're an admin, using an Okta login token.
2. You register agent `billing` on the broker (the group `spiffe-render-agent-billing` is stored with it as a label).
3. You ask the broker for a badge with the **broker API key** to check it works.
4. You run the full Okta chain in Postman.

### Step 6.1: Get your admin (broker) token in Postman
The admin token is needed only for **registering** agents (6.2). Asking for badges (6.3, Postman) uses the broker API key instead.
1. Postman → **New → HTTP** → **Authorization** tab → Type **OAuth 2.0** → **Configure New Token**:

| Field | Enter |
|---|---|
| Grant type | `Authorization Code (With PKCE)` |
| Callback URL | tick **Authorize using browser** |
| Auth URL | `https://oktaforai.oktapreview.com/oauth2/<BROKER_AS_ID>/v1/authorize` |
| Access Token URL | `https://oktaforai.oktapreview.com/oauth2/<BROKER_AS_ID>/v1/token` |
| Client ID / Client Secret | `render-svid-broker-login` (Step 2.5) |
| Scope | `openid svid:request` |
| Client Authentication | `Send as Basic Auth header` |

2. **Get New Access Token** → sign in → **Use Token** → copy the **Access Token** (`eyJ…`).

✅ Check it (laptop terminal):
```
T=eyJ...paste...
echo "$T" | cut -d. -f2 | tr '_-' '/+' | base64 -d 2>/dev/null; echo
```
You must see `"iss":"https://oktaforai.oktapreview.com/oauth2/<BROKER_AS_ID>"`, `svid:request` in `scp`, and `"groups":["spiffe-render-admins", ...]`.
❗ No `groups`: redo Step 2.2 point 4, then get a new token. The token lasts 1 hour.

```
export ADMIN_TOKEN='eyJ...paste...'
export BROKER=https://svid-broker-render.onrender.com
export SVID_API_KEY='sk_svid_...'     # from ~/.okta/render-secrets.env
```
❗ `export` works only in that terminal window.

### Step 6.2: Register the agent
```
curl -s $BROKER/register \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"agent":"billing","group":"spiffe-render-agent-billing"}'
```
✅ `{"spiffe_id": "spiffe://render.erkumar.us/agent/billing", "group": "spiffe-render-agent-billing", "status": "registered"}`.
Running it again is harmless (`already registered`). The group can't be changed this way; to change it, remove the agent (9.1) and register again.
```
curl -s $BROKER/entries -H "Authorization: Bearer $ADMIN_TOKEN"
```

### Step 6.3: Ask the broker for a badge (SVID)
```
curl -s $BROKER/svid \
  -H "Authorization: Bearer $SVID_API_KEY" -H "Content-Type: application/json" \
  -d '{"agent":"billing","audience":"https://oktaforai.oktapreview.com"}'
```
✅ The reply contains `"svid": "eyJ..."` and `"spiffe_id": "spiffe://render.erkumar.us/agent/billing"`.

**`audience` is required on every `/svid` call.** Use the issuer of the Okta server you'll send that SVID to; each SVID only works there:

| SVID is used for | `audience` |
|---|---|
| Org server calls (sign-in code → `id_token`, `id_token` → ID-JAG) | `https://oktaforai.oktapreview.com` |
| `render-mcp-resource` (ID-JAG → access token) | `https://oktaforai.oktapreview.com/oauth2/aus17dostidprAfbd1d8` |
| Any other Okta authorization server | `https://oktaforai.oktapreview.com/oauth2/<its ID>` |

Any `https://` URL is accepted. To limit it, set `ALLOWED_AUDIENCES` on `svid-broker-render` (comma-separated list).

❗ Common replies:

| Reply | Meaning |
|---|---|
| `missing or invalid API key` (on `/svid`) | Wrong or missing `SVID_API_KEY` in the `Authorization: Bearer` header |
| `SVID_API_KEY is not configured on the broker` (503) | Add `SVID_API_KEY` to `svid-broker-render` (Step 4.2) and redeploy |
| `token inactive or missing scope` (on `/register`, `/entries`) | Token expired or not from `render-svid-broker`; redo 6.1 |
| `admin only` / `registration requires the admin group` | `groups` missing from the token, or you're not in `spiffe-render-admins` |
| `group is required` | Add `"group":"spiffe-render-agent-…"` to the register command |
| `… is not registered` | Do 6.2 for that agent name |
| `audience is required …` | Add `"audience"` to the request: the issuer of the Okta server the SVID will be sent to (table below) |
| `audience must be an https URL` | Send a full `https://…` URL, not `api://…` or a bare name |
| `audience must be one of …` | Only if `ALLOWED_AUDIENCES` is set on the broker: use a listed value, or add yours to that setting |

### Step 6.4: Run the whole Okta chain in Postman
1. **Import** `postman/Render-SPIFFE-Auth.postman_collection.json`.
2. Collection → **Variables** → fill **Current value**, then **Save**:

| Variable | Value |
|---|---|
| `orgUrl` | `https://oktaforai.oktapreview.com` (already set) |
| `brokerUrl` / `resourceUrl` | your Render addresses (already set to the default names) |
| `brokerApiKey` | the broker API key (`SVID_API_KEY`). Type it in **Current value** only, so it's never saved in an export |
| `brokerAgent` | `billing` |
| `agenticAppId` | AI agent Client ID (`wlp…`, Step 5.2) |
| `authorizationServerId` | `CUSTOM_AS_ID` (Step 2.4) |
| `scope` | `mcp:read mcp:write mcp:delete` |

3. **Get the `id_token` (requests 01a and 01b).** Open request **01a**, copy its URL into a **private browser window**, and sign in as the test user. The browser lands on `https://oauth.pstmn.io/v1/callback?code=Xy7...&state=abc123`. Copy the text after `code=` up to `&state` into the `auth_code` variable, **Save**, and within **60 seconds** send **01b**. ✅ The Console prints `id_token saved`.
4. Send **00** (✅ keys), **01** (✅ an SVID), **02** (✅ `access_token` = the **ID-JAG**), **03** (✅ `access_token` with `scope: mcp:read mcp:write mcp:delete`). 🎉 The chain works.

Postman gets a **new** SVID before 01b, 02 and 03 automatically, because Okta refuses a reused one.

> ⏱️ Two things expire: the sign-in code (60 s, redo 01a) and the `id_token` / ID-JAG (redo 01a → 02). The broker API key doesn't expire; rotate it when needed (9.1).

❗ Okta errors:

| Error at | Fix |
|---|---|
| 02/03 `invalid_client` | Check 5.1 (trust domain `render.erkumar.us` + bundle URL) and 5.2 (SPIFFE ID exactly the `spiffe_id` from request 01, **Activated**, Client ID = `agenticAppId`) |
| Pre-request script: `broker: missing or invalid API key` | `brokerApiKey` is empty or wrong; set it and **Save** |
| 01b `invalid_grant` | Code expired (60 s) or already used; redo 01a |
| Sign-in page: `redirect_uri` error | Add `https://oauth.pstmn.io/v1/callback` to the AI agent (5.2 point 4) |
| Sign-in page: user not assigned | Assign the test user to the AI agent |
| 02 `invalid_grant` | `id_token` expired, or not issued to this agent |
| 02 `invalid_scope` / `access_denied` | The agent has no connection to `render-mcp-resource` with those scopes (5.2 point 3) |
| 03 `invalid_grant` | `authorizationServerId` wrong, or the ID-JAG expired (run 02 again) |

### Step 6.5: Hand over to a developer
- **Existing agent:** give the developer the broker API key (securely, e.g. a password manager share) and assign them to the Okta AI agent so they can sign in (5.2 point 4). Nothing to do on the broker.
- **New agent `<name>`:** register it on the broker (6.2, any `spiffe-render-agent-<name>` group label) and create a new Okta AI agent with SPIFFE ID `spiffe://render.erkumar.us/agent/<name>` (5.2).

Send them the broker address, agent name, SPIFFE ID, the agent Client ID, `CUSTOM_AS_ID`, the Postman collection, and (securely) the broker API key. **Never send** the introspection secret or Render account access.

> 🔐 **What the API key means for access:** anyone holding the key can get badges for **every** registered agent; the Okta group stored with the agent is no longer checked on `/svid`. Okta still decides what the agent can do: the user must sign in to the agent, and the agent's connections and scopes limit the access token. To cut someone off, rotate the key (9.1).

---

## Part 7: Billing resource demo (`mcp:read`, `mcp:write`, `mcp:delete`)

| Address (on `https://mcp-resource-render.onrender.com`) | Needs | What it does |
|---|---|---|
| `/` | nothing | Live dashboard. Paste a token; changes appear instantly |
| `GET /invoices`, `GET /invoices/{id}` | `mcp:read` | Read invoices |
| `GET /events` | `mcp:read` | Live stream of changes (the dashboard uses it) |
| `POST /invoices` | `mcp:write` | Create. Body `{"customer":"Acme","amount":100}` |
| `POST /invoices/{id}/pay` | `mcp:write` | Mark paid |
| `DELETE /invoices/{id}` | `mcp:delete` | Delete (`mcp:write` alone is **not** enough) |
| `POST /mcp` | the scope of each tool | MCP tools `list_invoices`, `get_invoice` (read), `create_invoice`, `pay_invoice` (write), `delete_invoice` (delete) |
| `GET /whoami` | any valid token | Shows the user, the agent (`cid`) and the scopes |

It checks every token's **signature**, **issuer** (`https://oktaforai.oktapreview.com/oauth2/<CUSTOM_AS_ID>`), **audience** (`api://render-mcp-resource`), **expiry** and **scope**. A token without the needed scope gets **403 `insufficient_scope`**. Data starts with 5 sample invoices and is kept on the `mcp-data` disk.

### Step 7.1: The demo
1. Open `https://mcp-resource-render.onrender.com/`, paste `access_token` (Postman → collection Variables), click **Connect**. ✅ 5 invoices and the label **live**.
2. In Postman send:
   - **04** who am I: the user, the agent and the scopes.
   - **05** read: lists invoices.
   - **06** write: creates *Wayne Enterprises*. ✅ Appears **instantly** in the browser.
   - **07** write: pays it. ✅ Turns *paid*.
   - **08 / 09** MCP: lists the tools, creates an invoice through MCP.
   - **10** delete: deletes the invoice from 06. ✅ Disappears from the browser.
   - **11** MCP delete: deletes through `delete_invoice`.
3. **Show the scope protection.** Change `scope`, run **01a → 01b → 02 → 03** again, then:

| `scope` set to | Send | ✅ Result |
|---|---|---|
| `mcp:read` | **06** | `403 insufficient_scope: this needs scope mcp:write` |
| `mcp:read mcp:write` | **10** | `403 insufficient_scope: this needs scope mcp:delete` |
| `mcp:read mcp:write mcp:delete` | **10** | `200`, invoice deleted |

### Step 7.2: Something went wrong?

| What you see | Fix |
|---|---|
| `401 wrong audience (expected …)` | `RESOURCE_AUDIENCE` (env group `spiffe-render`) ≠ the `render-mcp-resource` Audience in Okta. Fix it in Render → **Environment Groups**; the service redeploys |
| `401 wrong issuer` | `CUSTOM_AS_ID` on `mcp-resource-render` is wrong |
| `401 token expired` | Access tokens last about 1 hour; run 01a → 03 again |
| `403 insufficient_scope` | The token lacks the scope; check 2.4 point 4, 5.2 point 3, and the Postman `scope` |
| 02 returns `invalid_scope` | The scope isn't allowed for the agent's connection (5.2) or the policy rule (2.4) |
| Dashboard says *disconnected* | The token expired; paste a new one |

---

## Part 8: Lock it down (don't skip)

1. SPIRE's own port (8081) listens only inside the container; Render exposes only the broker over HTTPS. Nothing to do.
2. Keep `INTROSPECT_CLIENT_SECRET` only in Render. Never commit `.env` or `env.txt`.
3. Turn on **two-factor login** for Render, GitHub and Okta admin, and keep the GitHub repo **private**.
4. Narrow the `render-mcp-resource` access policy (2.4) to the `render-billing` agent instead of *All clients*.
5. Render snapshots disks daily. To restore SPIRE keys: service → **Disks → Snapshots**.
6. Don't put any login page in front of `/jwks.json`; Okta must read it.

---

## Part 9: Reference

### 9.1 Everyday tasks

| I want to… | Do this |
|---|---|
| See status | Render dashboard: each service shows **Live** / **Failed** |
| See errors | Service → **Logs** |
| See who got badges | `svid-broker-render` → **Shell** → `tail -n 50 /var/lib/spire/logs/audit.log` |
| See who read/wrote invoices | `mcp-resource-render` → **Shell** → `tail -n 30 /data/audit.log` |
| List SPIRE entries | `svid-broker-render` → **Shell** → `sh /app/spire.sh entry show` |
| Remove an agent | Shell → `sh /app/spire.sh entry show -spiffeID spiffe://render.erkumar.us/agent/billing`, copy **Entry ID**, then `sh /app/spire.sh entry delete -entryID <id>` |
| Rotate the broker API key | Set `SVID_API_KEY` to `newkey,oldkey` (both work), update callers, then set it to `newkey` only. Each change: service → **Environment** → Save → redeploy |
| Remove someone's ability to get badges | Rotate the broker API key (they no longer have the new one) |
| Remove an admin | Remove them from `spiffe-render-admins` (takes effect with their next admin token, within 1 hour) |
| Block a person completely | Deactivate them in Okta (immediate) |
| Change a setting | **Environment Groups → spiffe-render** (shared) or service → **Environment**; services redeploy |
| Update the code | `git push`; Render redeploys automatically (short pause because of the disk) |
| Reset demo invoices | `mcp-resource-render` → Shell → `rm /data/billing.sqlite3`, then **Manual Deploy → Restart service** |

### 9.2 Troubleshooting

| What you see | Fix |
|---|---|
| Blueprint: `render.yaml not found` / `failed to read dockerfile` | `render.yaml` must be at the **top** of the repo (Part 3) |
| Log: `TRUST_DOMAIN must be set` | Env group `spiffe-render` isn't linked to the service (service → **Environment → Link group**) |
| Log: `KeyError: 'INTROSPECT_CLIENT_ID'` (or `_SECRET`) | Missing setting on `svid-broker-render`; add it (Step 4.2) |
| Log: `CUSTOM_AS_ID is required` | Missing on `mcp-resource-render`; add it |
| Log: `spire-server did not become healthy` | Read the lines above it. Usually the `spire-data` disk isn't mounted at `/var/lib/spire` |
| `/jwks.json` error mentioning `spire-server` | SPIRE stopped; **Manual Deploy → Restart service**, then read the logs |
| Health check failing / keeps restarting | The apps listen on Render's `$PORT` automatically; don't set `BROKER_PORT` or `RESOURCE_PORT` in Render |
| `audience must be one of …` | `ALLOWED_AUDIENCES` is set on `svid-broker-render` and your audience isn't in it |
| Okta `invalid_client` right after a fresh SVID | The SVID's `audience` doesn't match the Okta server you sent it to (see 6.3) |
| Okta `invalid_client` | Check 5.1 (trust domain + bundle URL) and 5.2 (exact SPIFFE ID, credential **Activated**, right Client ID) |
| Broker returns **409** issuer mismatch | Leave `issuer` out of the `/svid` request (SVIDs have no `iss`) |

When asking for help, share the service **Logs**. They contain no secrets.

### 9.3 Optional: your own web address
The `onrender.com` addresses work as they are; no DNS is needed. If you want a nicer name such as `svid.<your-domain>`:
1. Service → **Settings → Custom Domains → Add** → enter the name.
2. At your DNS provider, add a **CNAME** from that name to `svid-broker-render.onrender.com` (if the provider is Cloudflare, set it to **DNS only**, grey cloud).
3. Wait for Render to show **Certificate issued**, then change the **Bundle URL** in Okta (5.1) and `brokerUrl` in Postman. The trust domain `render.erkumar.us` stays the same.

### 9.4 Cost
Two **Starter** web services plus two 1 GB disks: about **$7 per service per month + $0.25 per GB per disk**. With a disk, each service runs as one instance and pauses briefly on each deploy.

### 9.5 Files in this folder

| File | Purpose |
|---|---|
| `render.yaml` | Render Blueprint: both services, disks, environment group |
| `broker/Dockerfile` | One image with SPIRE server + broker |
| `broker/start.sh` | Starts SPIRE, waits until healthy, then starts the broker |
| `broker/svid_broker.py` | The broker program |
| `spire/server/server.conf` | SPIRE settings (trust domain comes from `TRUST_DOMAIN`) |
| `scripts/spire.sh` | SPIRE command shortcut, used from the Render Shell |
| `resource/` | Billing resource server: `app.py`, `dashboard.html`, `Dockerfile` |
| `postman/Render-SPIFFE-Auth.postman_collection.json` | Postman collection for the full chain and the resource (requests 00–11) |
| `docs/OKTA-SETUP-LOG.md` | Detailed log of every Okta component created (API calls, IDs, console paths, troubleshooting) |
| `docs/okta-api-calls.log` | Raw API call log (secrets redacted) |
| `docs/architecture.d2` | The architecture diagram (10.1) in D2 format |
| `.gitignore` | Keeps `.env` and `env.txt` out of git |

---

## Part 10: Architecture and sequence diagrams

The diagrams are in **Mermaid**. They display as pictures on GitHub, at https://mermaid.live, and in VS Code's Markdown preview (`Cmd + Shift + V`, with the *Markdown Preview Mermaid Support* extension). Don't open them in a **D2** viewer: it reports `unexpected text after map key`. A D2 version of 10.1 is in [`docs/architecture.d2`](docs/architecture.d2) (paste into https://play.d2lang.com).

### 10.1 Architecture: what runs where

```mermaid
flowchart LR
    subgraph Client["Developer laptop / AI agent"]
        PM["Postman or agent code"]
        BR["Browser: live dashboard"]
    end

    subgraph RENDER["Render (HTTPS on onrender.com)"]
        subgraph S1["Service svid-broker-render (one container)"]
            BRK["svid-broker :$PORT<br/>(POST /svid needs broker API key)"]
            SS["spire-server (127.0.0.1 only)<br/>trust domain render.erkumar.us"]
        end
        KEYS[("Disk spire-data<br/>SPIRE keys + entries + audit.log")]
        subgraph S2["Service mcp-resource-render"]
            RS["mcp-resource :$PORT<br/>REST + MCP + live events"]
        end
        DB[("Disk mcp-data<br/>billing.sqlite3 + audit.log")]
    end

    subgraph OKTA["Okta oktaforai.oktapreview.com"]
        ORG["Org auth server<br/>(token exchange to ID-JAG)"]
        BAS["render-svid-broker auth server<br/>(scope svid:request, groups)"]
        CAS["render-mcp-resource auth server<br/>(mcp:read, mcp:write, mcp:delete)"]
        SP["SPIFFE provider<br/>trust domain render.erkumar.us"]
        AG["AI agent wlp1792c49uvt003G1d8<br/>spiffe://render.erkumar.us/agent/billing"]
    end

    PM -- "https://svid-broker-render.onrender.com" --> BRK
    PM -- "https://mcp-resource-render.onrender.com" --> RS
    BR -- "https://mcp-resource-render.onrender.com" --> RS
    BRK -- "admin socket (same container)" --> SS
    SS --- KEYS
    RS --- DB
    BRK -- "introspect admin token (/register, /entries)" --> BAS
    RS -- "fetch signing keys" --> CAS
    SP -- "bundle URL: /jwks.json" --> BRK
    PM -- "sign in, token exchange, jwt-bearer" --> OKTA
    AG -.-> SP
```

How to read it:
- Render terminates HTTPS and forwards to each container's `$PORT`. No tunnel and no DNS records.
- **SPIRE server and broker share one container**, so the broker reaches SPIRE through a local socket. SPIRE isn't reachable from the internet.
- **Disks** keep SPIRE's signing keys and the billing data across restarts and deploys.
- **Okta** downloads the broker's `/jwks.json` to check every badge the agent presents.
- **mcp-resource** accepts only Okta access tokens from the `render-mcp-resource` auth server, and checks the scope per action.

### 10.2 Sequence: from login to reading and writing data

```mermaid
sequenceDiagram
    autonumber
    actor U as User / developer
    participant P as Postman (agent)
    participant B as SVID broker<br/>svid-broker-render.onrender.com
    participant S as SPIRE server<br/>(same container)
    participant O as Okta org AS
    participant BA as Okta render-svid-broker AS
    participant C as Okta render-mcp-resource AS
    participant R as Billing resource<br/>mcp-resource-render.onrender.com

    Note over U,BA: A. Admin only: get an admin token to register the agent (Steps 6.1-6.2)
    U->>BA: Sign in (Authorization Code + PKCE), scope svid:request
    BA-->>U: Broker access token (groups: spiffe-render-agent-billing)

    Note over U,O: B. User signs in to the agent (01a, 01b)
    U->>O: /authorize?client_id=wlp... (browser)
    O-->>U: Authorization code
    P->>B: POST /svid {agent: billing, audience: org}<br/>Bearer = broker API key
    B->>B: Check API key (constant-time)
    B->>S: jwt mint spiffe://render.erkumar.us/agent/billing
    S-->>B: SVID #1 (5 min)
    B-->>P: SVID #1
    P->>O: /token grant=authorization_code + code + SVID #1
    O->>B: GET /jwks.json (check the badge signature)
    O-->>P: id_token

    Note over P,O: C. Token exchange to an ID-JAG (02)
    P->>B: POST /svid (audience: org) → SVID #2
    P->>O: /token grant=token-exchange, subject_token=id_token, SVID #2
    O-->>P: ID-JAG

    Note over P,C: D. Get the access token (03)
    P->>B: POST /svid (audience: render-mcp-resource AS) → SVID #3
    P->>C: /token grant=jwt-bearer, assertion=ID-JAG, SVID #3
    C-->>P: Access token (scope mcp:read mcp:write mcp:delete)

    Note over P,R: E. Use the data (04–11)
    P->>R: GET /invoices (Bearer access token)
    R->>C: Fetch signing keys (cached)
    R-->>P: 200 invoices (needs mcp:read)
    P->>R: POST /invoices
    R-->>P: 201 created (needs mcp:write) → shown live in the browser
    P->>R: DELETE /invoices/{id}
    alt token has mcp:delete
        R-->>P: 200 deleted
    else no mcp:delete
        R-->>P: 403 insufficient_scope
    end
```

Key rules:
- **A new SVID for every Okta call** (#1, #2, #3). Okta refuses a badge it has already seen.
- **Each SVID has exactly one audience:** the Okta server it's sent to.
- **Three different credentials:** the *broker API key* (lets a program ask for badges), the *admin token* (lets an admin register agents), and the *access token* (lets the agent use billing data). They are never interchangeable.
- **Scopes decide actions:** read, write and delete are checked separately on every request.
