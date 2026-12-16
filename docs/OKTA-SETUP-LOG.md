# Setup Log: Render SPIFFE Demo (Okta `oktaforai.oktapreview.com` + Render)

This is the record of every Okta component created for the Render deployment: what it is, the exact API call, the IDs it produced, where to see it in the Admin Console, and any problems hit along the way.

**Rules followed**
- Only **new** components, all with a `render-` / `spiffe-render-` prefix. No existing group, app, auth server, policy, user or Render service was changed.
- The only changes touching existing objects are **memberships**: two existing users were added to the new groups, and the new groups were assigned to the new login app.
- Secrets are **never** written here. Client secrets live only in `~/.okta/render-secrets.env` on the Mac (permission `600`).
- The raw request/response log (secrets redacted) is [`okta-api-calls.log`](okta-api-calls.log).

| | |
|---|---|
| Tenant | `https://oktaforai.oktapreview.com` (admin: `https://oktaforai-admin.oktapreview.com`) |
| Created by | API token of `rajesh.kumar@okta.com` (stored in `~/.okta/oktaforai.env`, permission `600`) |
| Date | 2026-12-16 (UTC 20:27–20:30) |
| Method | Okta Management API (`curl`, header `Authorization: SSWS <token>`) |

---

## 1. Summary of what exists now

| # | Component | Name | ID | Status |
|---|---|---|---|---|
| 1 | Group | `spiffe-render-admins` | `00g17doufodoQugZJ1d8` | ✅ created |
| 2 | Group | `spiffe-render-agent-billing` | `00g17dosijyqx64z21d8` | ✅ created |
| 3 | Authorization server | `render-svid-broker` | `aus17dos427YxnQ5L1d8` | ✅ created |
| 3a | ↳ Scope | `svid:request` | `scp17douxd8UYRFlv1d8` | ✅ |
| 3b | ↳ Claim | `groups` (starts with `spiffe`) | `ocl17dovc15ShnkQG1d8` | ✅ |
| 3c | ↳ Policy | `Developers` | `00p17dow95y1hUHok1d8` | ✅ |
| 3d | ↳ Rule | `Allow svid` | `0pr17douf8gaHHiEE1d8` | ✅ |
| 4 | Authorization server | `render-mcp-resource` | `aus17dostidprAfbd1d8` | ✅ created |
| 4a | ↳ Scopes | `mcp:read` / `mcp:write` / `mcp:delete` | `scp17douc0v3zIY4A1d8` / `scp17dowejkXbq1uX1d8` / `scp17douqvvxRnrz91d8` | ✅ |
| 4b | ↳ Policy | `AI agents` | `00p17dotwmsxr8qqS1d8` | ✅ |
| 4c | ↳ Rule | `Allow agent` | `0pr17dowkm5faGUV61d8` | ✅ |
| 5 | App (API Services) | `render-svid-broker-introspect` | `0oa17dov1qjlTbRTs1d8` (= Client ID) | ✅ created |
| 6 | App (OIDC Web) | `render-svid-broker-login` | `0oa17dov3zd9vCFaE1d8` (= Client ID) | ✅ created |
| 7 | SPIFFE trust domain | `render.erkumar.us` | — | ⏳ next (Render is live) |
| 8 | AI agent + SPIFFE credential | `render-billing` | — | ⏳ next |

**Memberships and assignments**

| What | Members |
|---|---|
| `spiffe-render-admins` | `rajesh.kumar@okta.com` (`00uunfszgfOLQeDKm1d7`) |
| `spiffe-render-agent-billing` | `rajesh.kumar@okta.com`, `oktaforai@atko.email` (`00uvv3ufalJe60USM1d7`, normal user) |
| App `render-svid-broker-login` assigned to | `spiffe-render-admins`, `spiffe-render-agent-billing` |

**Values for Render and Postman**

| Setting | Value | Used in |
|---|---|---|
| `OKTA_DOMAIN` | `oktaforai.oktapreview.com` | `render.yaml` (env group) |
| `BROKER_AS_ID` | `aus17dos427YxnQ5L1d8` | Render, `svid-broker-render` |
| `CUSTOM_AS_ID` | `aus17dostidprAfbd1d8` | Render, both services; Postman `authorizationServerId` |
| `INTROSPECT_CLIENT_ID` | `0oa17dov1qjlTbRTs1d8` | Render, `svid-broker-render` |
| `INTROSPECT_CLIENT_SECRET` | in `~/.okta/render-secrets.env` | Render, `svid-broker-render` (typed at Blueprint creation) |
| `ADMIN_GROUP` | `spiffe-render-admins` | `render.yaml` (env group) |
| `RESOURCE_AUDIENCE` | `api://render-mcp-resource` | `render.yaml` (env group) |
| Login app Client ID | `0oa17dov3zd9vCFaE1d8` | Postman OAuth 2.0 (README Step 6.1) |
| Login app Client secret | in `~/.okta/render-secrets.env` | Postman only |
| Broker issuer | `https://oktaforai.oktapreview.com/oauth2/aus17dos427YxnQ5L1d8` | Postman Auth / Token URL |
| Resource issuer | `https://oktaforai.oktapreview.com/oauth2/aus17dostidprAfbd1d8` | Checked by the billing resource |

To read the secrets on the Mac: `cat ~/.okta/render-secrets.env` (copy them straight into Render / Postman; don't paste into chat or docs).

---

## 2. Pre-checks (read-only)

Before creating anything, the names were checked so nothing existing would be reused or overwritten.

| Check | API | Result |
|---|---|---|
| Token works | `GET /api/v1/users/me` | `rajesh.kumar@okta.com`, ACTIVE |
| AI Agents API enabled | `GET /workload-principals/api/v1/ai-agents?limit=1` | `200` |
| User `rajesh.kumar@okta.com` | `GET /api/v1/users/rajesh.kumar@okta.com` | `00uunfszgfOLQeDKm1d7`, ACTIVE |
| User `oktaforai@atko.email` | `GET /api/v1/users/oktaforai@atko.email` | `00uvv3ufalJe60USM1d7`, ACTIVE |
| Group names free | `GET /api/v1/groups?q=spiffe-render-…` | 0 matches each |
| Auth server names free | `GET /api/v1/authorizationServers?q=render` | 0 matches |
| App names free | `GET /api/v1/apps?q=render-svid` | 0 matches |

---

## 3. Component details

Each section shows the API call used, then the same thing in the Admin Console (to check it, or to recreate it by hand).

### 3.1 Groups

**API**
```
POST /api/v1/groups
{"profile":{"name":"spiffe-render-admins","description":"Render SVID broker admins (register agents, list entries). Created for Render SPIFFE demo."}}
→ 200, id 00g17doufodoQugZJ1d8

POST /api/v1/groups
{"profile":{"name":"spiffe-render-agent-billing","description":"Users allowed to use broker agent billing (spiffe://render.erkumar.us/agent/billing). Render SPIFFE demo."}}
→ 200, id 00g17dosijyqx64z21d8

PUT /api/v1/groups/00g17doufodoQugZJ1d8/users/00uunfszgfOLQeDKm1d7   → 204   (rajesh → admins)
PUT /api/v1/groups/00g17dosijyqx64z21d8/users/00uunfszgfOLQeDKm1d7   → 204   (rajesh → agent-billing)
PUT /api/v1/groups/00g17dosijyqx64z21d8/users/00uvv3ufalJe60USM1d7   → 204   (oktaforai → agent-billing)
```

**Console:** Directory → Groups → search `spiffe-render` → open the group → **People**.

**Why the names start with `spiffe`:** the `groups` claim on `render-svid-broker` (3.2) only includes groups whose name starts with `spiffe`. A group named differently would not appear in the broker token, and the broker would refuse the user.

**Role of each group**
- `spiffe-render-admins` = the broker's `ADMIN_GROUP`. Members may call `/register` and `/entries`, and may get SVIDs for any agent.
- `spiffe-render-agent-billing` = the group the `billing` agent is registered with (README Step 6.2). Members may get SVIDs for `spiffe://render.erkumar.us/agent/billing` only.

### 3.2 Authorization server `render-svid-broker` (gives `BROKER_AS_ID`)

Issues the **broker token** a person shows to the broker. The broker introspects it and reads `scp` and `groups`.

**API**
```
POST /api/v1/authorizationServers
{"name":"render-svid-broker","description":"Issues broker tokens (scope svid:request + groups claim) for the Render SVID broker.","audiences":["api://render-svid-broker"]}
→ 200, id aus17dos427YxnQ5L1d8

POST /api/v1/authorizationServers/aus17dos427YxnQ5L1d8/scopes
{"name":"svid:request","displayName":"Request SVIDs","description":"Ask the Render SVID broker for JWT-SVIDs","consent":"IMPLICIT","metadataPublish":"ALL_CLIENTS"}
→ 200, id scp17douxd8UYRFlv1d8

POST /api/v1/authorizationServers/aus17dos427YxnQ5L1d8/claims
{"name":"groups","status":"ACTIVE","claimType":"RESOURCE","valueType":"GROUPS","value":"spiffe","group_filter_type":"STARTS_WITH","alwaysIncludeInToken":true,"conditions":{"scopes":[]}}
→ 200, id ocl17dovc15ShnkQG1d8

POST /api/v1/authorizationServers/aus17dos427YxnQ5L1d8/policies
{"type":"OAUTH_AUTHORIZATION_POLICY","status":"ACTIVE","name":"Developers","description":"Broker tokens for people","priority":1,"conditions":{"clients":{"include":["ALL_CLIENTS"]}}}
→ 200, id 00p17dow95y1hUHok1d8

POST /api/v1/authorizationServers/aus17dos427YxnQ5L1d8/policies/00p17dow95y1hUHok1d8/rules
{"type":"RESOURCE_ACCESS","name":"Allow svid","priority":1,
 "conditions":{"people":{"groups":{"include":["EVERYONE"]}},"grantTypes":{"include":["authorization_code"]},"scopes":{"include":["openid","svid:request"]}},
 "actions":{"token":{"accessTokenLifetimeMinutes":60,"refreshTokenLifetimeMinutes":0,"refreshTokenWindowMinutes":10080}}}
→ 200, id 0pr17douf8gaHHiEE1d8
```

**Console:** Security → API → Authorization Servers → `render-svid-broker`

| Tab | What you should see |
|---|---|
| Settings | Audience `api://render-svid-broker`; Issuer `https://oktaforai.oktapreview.com/oauth2/aus17dos427YxnQ5L1d8` |
| Scopes | `svid:request` (plus Okta's built-in `openid`, `profile`, …) |
| Claims | `groups`, Access Token, Groups, filter *Starts with* `spiffe`, any scope |
| Access Policies | `Developers` (All clients) → rule `Allow svid`: Authorization Code, any user, scopes `openid` + `svid:request`, access token 1 hour |

**Who may get a broker token:** the policy says "all clients", but in practice only users assigned to `render-svid-broker-login` (3.5) can sign in through it. That app is assigned only to the two `spiffe-render-*` groups.

### 3.3 Authorization server `render-mcp-resource` (gives `CUSTOM_AS_ID`)

Issues the agent's **final access token** (via ID-JAG + `jwt-bearer`), and is the issuer the billing resource checks.

**API**
```
POST /api/v1/authorizationServers
{"name":"render-mcp-resource","description":"Issues access tokens for the Render billing resource (mcp:read/write/delete) via ID-JAG jwt-bearer.","audiences":["api://render-mcp-resource"]}
→ 200, id aus17dostidprAfbd1d8

POST /api/v1/authorizationServers/aus17dostidprAfbd1d8/scopes   (×3)
{"name":"mcp:read",  "description":"Read billing data",              "consent":"IMPLICIT","metadataPublish":"ALL_CLIENTS"}  → scp17douc0v3zIY4A1d8
{"name":"mcp:write", "description":"Create and update billing data", "consent":"IMPLICIT","metadataPublish":"ALL_CLIENTS"}  → scp17dowejkXbq1uX1d8
{"name":"mcp:delete","description":"Delete billing data",            "consent":"IMPLICIT","metadataPublish":"ALL_CLIENTS"}  → scp17douqvvxRnrz91d8

POST /api/v1/authorizationServers/aus17dostidprAfbd1d8/policies
{"type":"OAUTH_AUTHORIZATION_POLICY","status":"ACTIVE","name":"AI agents","description":"ID-JAG jwt-bearer for the render-billing agent","priority":1,"conditions":{"clients":{"include":["ALL_CLIENTS"]}}}
→ 200, id 00p17dotwmsxr8qqS1d8

POST /api/v1/authorizationServers/aus17dostidprAfbd1d8/policies/00p17dotwmsxr8qqS1d8/rules
{"type":"RESOURCE_ACCESS","name":"Allow agent","priority":1,
 "conditions":{"people":{"groups":{"include":["EVERYONE"]}},"grantTypes":{"include":["urn:ietf:params:oauth:grant-type:jwt-bearer"]},"scopes":{"include":["mcp:read","mcp:write","mcp:delete"]}},
 "actions":{"token":{"accessTokenLifetimeMinutes":60,"refreshTokenLifetimeMinutes":0,"refreshTokenWindowMinutes":10080}}}
→ 200, id 0pr17dowkm5faGUV61d8
```

**Console:** Security → API → Authorization Servers → `render-mcp-resource`

| Tab | What you should see |
|---|---|
| Settings | Audience `api://render-mcp-resource` (must equal `RESOURCE_AUDIENCE` in `render.yaml`); Issuer `…/oauth2/aus17dostidprAfbd1d8` |
| Scopes | `mcp:read`, `mcp:write`, `mcp:delete` |
| Access Policies | `AI agents` (All clients) → rule `Allow agent`: grant **JWT Bearer**, any user, those 3 scopes, 1 hour |

**Tightening later (optional):** once the AI agent exists (3.7), the policy can be changed from *All clients* to just `render-billing`. Only this new server would be touched.

### 3.4 App `render-svid-broker-introspect` (gives `INTROSPECT_CLIENT_ID` / `_SECRET`)

A confidential client the broker uses to call `/oauth2/aus17dos427YxnQ5L1d8/v1/introspect`.

**API**
```
POST /api/v1/apps
{"name":"oidc_client","label":"render-svid-broker-introspect","signOnMode":"OPENID_CONNECT",
 "credentials":{"oauthClient":{"token_endpoint_auth_method":"client_secret_basic","autoKeyRotation":true}},
 "settings":{"oauthClient":{"application_type":"service","grant_types":["client_credentials"],"response_types":["token"]}}}
→ 200, id / client_id 0oa17dov1qjlTbRTs1d8, client_secret → ~/.okta/render-secrets.env
```

**Console:** Applications → Applications → `render-svid-broker-introspect` → **General**: type *API Services*, client authentication *Client secret*, grant *Client Credentials*.

### 3.5 App `render-svid-broker-login` (for Postman broker tokens)

The app a person signs in through to get a broker token from `render-svid-broker`.

**API**
```
POST /api/v1/apps
{"name":"oidc_client","label":"render-svid-broker-login","signOnMode":"OPENID_CONNECT",
 "credentials":{"oauthClient":{"token_endpoint_auth_method":"client_secret_basic","autoKeyRotation":true}},
 "settings":{"oauthClient":{"application_type":"web","grant_types":["authorization_code"],"response_types":["code"],
   "redirect_uris":["https://oauth.pstmn.io/v1/callback"],"consent_method":"REQUIRED","issuer_mode":"DYNAMIC"}}}
→ 200, id / client_id 0oa17dov3zd9vCFaE1d8, client_secret → ~/.okta/render-secrets.env

PUT /api/v1/apps/0oa17dov3zd9vCFaE1d8/groups/00g17doufodoQugZJ1d8  {}  → 200   (spiffe-render-admins)
PUT /api/v1/apps/0oa17dov3zd9vCFaE1d8/groups/00g17dosijyqx64z21d8  {}  → 200   (spiffe-render-agent-billing)
```

**Console:** Applications → `render-svid-broker-login` → **General**: *Web*, grant *Authorization Code*, redirect `https://oauth.pstmn.io/v1/callback`. **Assignments**: the two `spiffe-render-*` groups.

PKCE: Postman sends PKCE *and* the client secret (Basic auth). Okta Web apps accept this, so no extra setting should be needed (not yet tested; confirmed in README Step 6.1).

### 3.6 SPIFFE trust domain `render.erkumar.us` ⏳

Not created yet. Okta checks the bundle URL, so it needs the broker to be **live** on Render first.

| Field | Value |
|---|---|
| Trust domain | `render.erkumar.us` |
| Bundle URL | `https://svid-broker-render.onrender.com/jwks.json` (use the real Render address) |

Console: Security → Identity Providers → **SPIFFE providers** → **Add trust domain**. Will be logged here when done.

### 3.7 AI agent `render-billing` ⏳

Not created yet (it depends on 3.6).

| Setting | Value |
|---|---|
| Name | `render-billing` |
| Credential | SPIFFE (JWT-SVID), SPIFFE ID `spiffe://render.erkumar.us/agent/billing`, **Activated** |
| Managed connection | `render-mcp-resource`, scopes `mcp:read mcp:write mcp:delete` |
| Redirect URI | `https://oauth.pstmn.io/v1/callback` |
| Assigned | `spiffe-render-agent-billing` (both test users) |

Console: Directory → AI Agents → **Register agent**. Will be logged here when done (Client ID `wlp…` goes into Postman `agenticAppId`).

---

## 4. Verification done

| Check | How | Result |
|---|---|---|
| Broker AS is live | `GET /oauth2/aus17dos427YxnQ5L1d8/.well-known/oauth-authorization-server` | issuer `https://oktaforai.oktapreview.com/oauth2/aus17dos427YxnQ5L1d8` ✅ |
| Resource AS publishes the scopes | `GET /oauth2/aus17dostidprAfbd1d8/.well-known/oauth-authorization-server` | `mcp:read`, `mcp:write`, `mcp:delete` ✅ |
| Introspection client works | `POST /oauth2/aus17dos427YxnQ5L1d8/v1/introspect` with Basic auth (introspect app), `token=dummy` | `{"active":false}` ✅ (client authenticated; a dummy token is correctly inactive) |
| Group memberships | `GET /api/v1/users/{id}/groups` | rajesh: both groups; oktaforai: `spiffe-render-agent-billing` ✅ |
| Login app assignments | `GET /api/v1/apps/0oa17dov3zd9vCFaE1d8/groups` | both `spiffe-render-*` groups ✅ |

**Not yet tested** (needs a browser sign-in and the live broker): getting a real broker token and checking it contains `"groups":["spiffe-render-admins", …]` (README Step 6.1).

---

## 5. Troubleshooting log (issues hit during setup)

| # | When | What we saw | Cause | Fix |
|---|---|---|---|---|
| 1 | Loading the API token | `~/.okta/oktaforai.env:1: command not found: Okta`, then every API call `401` | The file was saved as `Okta API token=<token>` (the zsh `read` prompt text ended up as the variable name), so `OKTA_API_TOKEN` was never set | Rewrote the file as `OKTA_API_TOKEN=<token>` without printing the token |
| 2 | Same file | Permission was `644` (other Mac users could read the token) | `chmod 600` hadn't applied | Set to `600` |
| 3 | Verifying groups | `GET /api/v1/groups/{id}/users` returned `[]` right after the adds, even after waiting 3 s | The group → members list is eventually consistent; the adds (HTTP `204`) had worked | Checked from the user side instead: `GET /api/v1/users/{id}/groups` showed the memberships correctly. If the console shows an empty group for a minute, refresh later |

| 4 | Render, first broker deploy (`dep-dchg943l550s73f8ttk0`) | `update_failed`; log: `/app/start.sh: 4: TRUST_DOMAIN: TRUST_DOMAIN must be set`, `Exited with status 2` | Creating a service starts its first deploy immediately; the env group `spiffe-render` (which holds `TRUST_DOMAIN`) was created and linked a few seconds **after**, so that deploy ran without it. The image itself built fine | Triggered a new deploy (`dep-dchg9he1egvs73a1lll0`) after linking the group → **live**, log `spire-server healthy (trust domain render.erkumar.us)` |
| 5 | Render, first billing deploy (`dep-dchg9a6tlv9c73e1tfj0`) | Went **live**, but log showed `audience=api://mcp-resource` (the code default) | Same timing: the deploy started before the env group (with `RESOURCE_AUDIENCE=api://render-mcp-resource`) was linked. Tokens would have been rejected with `401 wrong audience` | Triggered a new deploy (`dep-dchg9o8u01pc739lsv9g`) → live with `audience=api://render-mcp-resource` |

**Lesson:** when creating services by API, create/link the env group first (or redeploy once after linking). A Blueprint created in the dashboard avoids this because it creates everything together.

Add new rows here for any issue during Okta round 2 or later.

---

## 6. Render deployment (2026-12-16)

**Rules followed:** only new resources were created in the Render workspace **My Workspace** (`tea-d21pl9u3jp1c7385nn90`). None of the ~20 existing services or env groups were changed.

### 6.1 Source code
| | |
|---|---|
| GitHub repo (new, **public**) | https://github.com/rajeshkumar-okta/spiffe-render, branch `main` |
| Created with | `gh repo create rajeshkumar-okta/spiffe-render --public --source . --push` |
| Not committed | `.env`, `env.txt` (old NAS secrets), `docs/okta-api-calls.log` (raw Okta responses) via `.gitignore` |
| Checked before push | Secret scan of all committed files (API keys, tokens, client secrets, private keys): clean |

Because the repo is public, it must never contain secrets. All secrets are only in Render's environment settings.

### 6.2 What was created (Render REST API, `https://api.render.com/v1`, key from the logged-in Render CLI)

| Resource | Name | ID | Details |
|---|---|---|---|
| Web service | `svid-broker-render` | `srv-dchg93rl550s73f8ts40` | Docker, `./broker/Dockerfile`, context `.`, Starter, Oregon, 1 instance, health `/health`, auto-deploy on push |
| ↳ Disk | `spire-data` | `dsk-dchg93rl550s73f8tsi0` | 1 GB at `/var/lib/spire` (SPIRE keys, datastore, audit log) |
| Web service | `mcp-resource-render` | `srv-dchg99mtlv9c73e1tecg` | Docker, `./resource/Dockerfile`, context `./resource`, Starter, Oregon, 1 instance, health `/health`, auto-deploy on push |
| ↳ Disk | `mcp-data` | `dsk-dchg99utlv9c73e1tev0` | 1 GB at `/data` (billing.sqlite3, audit log) |
| Env group | `spiffe-render` | `evg-dchg9a2fngtc7381oc2g` | Linked to both services |

**Addresses:** `https://svid-broker-render.onrender.com` and `https://mcp-resource-render.onrender.com` (the default names were free, so no suffix).

**Settings**

| Where | Key | Value |
|---|---|---|
| Env group `spiffe-render` | `TRUST_DOMAIN` | `render.erkumar.us` |
| | `OKTA_DOMAIN` | `oktaforai.oktapreview.com` |
| | `ADMIN_GROUP` | `spiffe-render-admins` |
| | `REQUIRED_SCOPE` | `svid:request` |
| | `SVID_TTL` | `300s` |
| | `RESOURCE_AUDIENCE` | `api://render-mcp-resource` |
| `svid-broker-render` | `CUSTOM_AS_ID` | `aus17dostidprAfbd1d8` |
| | `BROKER_AS_ID` | `aus17dos427YxnQ5L1d8` |
| | `INTROSPECT_CLIENT_ID` | `0oa17dov1qjlTbRTs1d8` |
| | `INTROSPECT_CLIENT_SECRET` | *(secret, set from `~/.okta/render-secrets.env`, not shown)* |
| `mcp-resource-render` | `CUSTOM_AS_ID` | `aus17dostidprAfbd1d8` |
| | `RESOURCE_DB` / `RESOURCE_AUDIT_LOG` | `/data/billing.sqlite3` / `/data/audit.log` |

**Deploys:** broker `dep-dchg943l550s73f8ttk0` (failed, see 5 #4) → `dep-dchg9he1egvs73a1lll0` **live**; billing `dep-dchg9a6tlv9c73e1tfj0` (wrong audience, see 5 #5) → `dep-dchg9o8u01pc739lsv9g` **live**.

### 6.3 Verification

| Check | Result |
|---|---|
| Broker log | `spire-server healthy (trust domain render.erkumar.us)`, `SVID broker on :10000` ✅ |
| `GET https://svid-broker-render.onrender.com/health` | `{"ok": true}` ✅ |
| `GET https://svid-broker-render.onrender.com/jwks.json` | 1 key, `use: jwt-svid` ✅ (this is the Okta bundle URL) |
| `POST /svid` without a token | `401` ✅ (refuses anonymous callers) |
| Billing log | `issuer=https://oktaforai.oktapreview.com/oauth2/aus17dostidprAfbd1d8  audience=api://render-mcp-resource` ✅ |
| `GET https://mcp-resource-render.onrender.com/health` | `{"ok": true}` ✅ |
| `GET /invoices` without a token | `401` ✅ |
| `GET /.well-known/oauth-protected-resource` | lists the `render-mcp-resource` issuer and `mcp:read/write/delete` ✅ |

### 6.4 Undo (Render, only these)
Dashboard → each service → **Settings → Delete service** (this also deletes its disk), then **Environment Groups → spiffe-render → Delete**; delete the GitHub repo `rajeshkumar-okta/spiffe-render` if no longer needed.

---

## 7. How to undo (Okta, only these new objects)

If this setup needs removing, delete **only** these IDs (in this order). Nothing else in the tenant is affected.

```
# apps: deactivate, then delete
POST   /api/v1/apps/0oa17dov3zd9vCFaE1d8/lifecycle/deactivate ; DELETE /api/v1/apps/0oa17dov3zd9vCFaE1d8
POST   /api/v1/apps/0oa17dov1qjlTbRTs1d8/lifecycle/deactivate ; DELETE /api/v1/apps/0oa17dov1qjlTbRTs1d8
# auth servers: deactivate, then delete
POST   /api/v1/authorizationServers/aus17dostidprAfbd1d8/lifecycle/deactivate ; DELETE /api/v1/authorizationServers/aus17dostidprAfbd1d8
POST   /api/v1/authorizationServers/aus17dos427YxnQ5L1d8/lifecycle/deactivate ; DELETE /api/v1/authorizationServers/aus17dos427YxnQ5L1d8
# groups (the two users stay; only the membership goes)
DELETE /api/v1/groups/00g17dosijyqx64z21d8
DELETE /api/v1/groups/00g17doufodoQugZJ1d8
```
When finished with the API token, revoke it: Security → API → **Tokens** → revoke, and delete `~/.okta/oktaforai.env`.
