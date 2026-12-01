# EV Infrastructure App — Retrospective Architecture Document

**Document Type:** Lessons Learned / Greenfield Build Guide  
**Date:** April 2026  
**Purpose:** With the benefit of everything built and learned, describe how this application should be designed from the start — centered on the two most operationally valuable features: **per-site charger capacity analysis** and **available electrical capacity for planning new installations.**

---

## 1. What We Actually Built (and What Matters)

Building revealed the vision more clearly than planning could. Most of the surface area of the application — project tracking, file management, department mapping, GeoJSON import, fleet importer confidence scoring — is infrastructure. It serves the two things that are genuinely useful in daily work:

**Feature 1 — Charger Capacity Analysis per Site**  
Given the vehicles assigned to a site and their real usage, how much charging power is actually needed? How does what is installed (or planned) compare to that demand? This is the question the `ChargerCapacitySection` answers: peak concurrent energy → required kW → gap against installed and planned charger kW.

**Feature 2 — Available Electrical Capacity**  
For each utility meter at a site: what is the theoretical maximum kW the service can deliver, what is the peak kW already consumed from 12 months of bills, and therefore how many kW remain available for new EV chargers without a utility upgrade?

Everything else in the application exists to feed those two calculations with clean data.

---

## 2. The Core Insight: Everything Is a Pipeline to Two Numbers

If starting over, the design should be organized around how data flows toward these two outputs:

```
Raw Data Sources                    Intermediate Models            Output
─────────────────────────────────────────────────────────────────────────────
FleetList.csv ──────────────────► Equipment (site_id, mc_code)
                                        │
GovGeotab telematics ───────────► EquipmentUsage (miles/mo)     ── Peak Concurrent kWh
                                        │                              ÷ charge hours
EquipmentCategory (kWh/mi) ─────► Energy demand per vehicle          = Required kW
                                        │                                   │
                                        └────────────────────────────────────┤
                                                                             │
Utility meter survey ───────────► Service (amps, voltage, phase)         Charger Gap
                                        │                              (installed vs needed)
Utility bills (kWh, kW peak) ───► UtilityBill (monthly)  ─── Available kW
                                        │                    = Theoretical kW
Charger inventory ───────────── ► Charger (kW, installed?) ─  - Peak Bill kW
```

Every data collection activity, every import script, every API endpoint is justifiable by whether it moves a site closer to having both of those output numbers populated.

---

## 3. Greenfield Data Model

If starting over, this is the minimum schema needed — with the right shape from day one.

### 3.1 Core Tables

**`sites`**
```sql
id, name, latitude, longitude,
address, city, department_id,
contact_name, contact_phone,
leased BOOLEAN, is_deleted BOOLEAN
```
No surprises here. `is_deleted` soft-delete is worth having from the start — sites get decommissioned, not erased.

---

**`services`** (one row per utility meter at a site)
```sql
id, site_id FK,
utility, utility_account, meter_number,
main_breaker_amps, voltage, phase_count,
power_factor FLOAT DEFAULT 0.95,
notes TEXT,
-- Interconnection tracking (needed from the start):
interconnection_application_date DATE,
interconnection_agreement_date DATE,
meter_install_date DATE,
rate_schedule VARCHAR,
is_deleted BOOLEAN
```
The interconnection fields were added late in Phase 5 planning. They belong here from day one because the utility interconnection process is one of the longest-lead items in a charger installation.

Key derived formula:
```
theoretical_kw = main_breaker_amps × voltage × sqrt(phase_count) × power_factor / 1000
available_kw   = theoretical_kw - peak_bill_kw_12mo
```

---

**`utility_bills`** (one row per meter per month)
```sql
id, service_id FK,
year INT, month INT,        -- 1–12
energy_usage FLOAT,         -- kWh
max_power FLOAT,            -- kW peak demand
UNIQUE(service_id, year, month)
```
The `max_power` column (peak kW from the bill) is what feeds the `available_kw` calculation. Without 12 months of bills, available capacity cannot be calculated. This data should be entered first when setting up a site.

---

**`equipment_categories`** (small lookup table — seed at startup)
```sql
code VARCHAR PK,            -- PV, LDU, LC, LDT, HD, MD, SN, OT, TR, LM, IN, CO, RM
description VARCHAR,
energy_per_mile FLOAT,      -- kWh per mile — the key value
miles_per_kwh FLOAT         -- optional inverse
```
This is what converts vehicle miles into energy demand. Getting the `energy_per_mile` values right for each category — calibrated against real telematics data — is the single most important data quality task in the system. In a greenfield build, populate this table before importing any vehicles.

---

**`equipment_catalog`** (MC code → category mapping)
```sql
mc_code VARCHAR PK,         -- Caltrans MC code (e.g., "E201A")
description VARCHAR,
equipment_category_code FK → equipment_categories.code
```
The catalog decouples the raw fleet MC code from the energy model. A new MC code in the fleet list only needs to be mapped to a category once, and all vehicles with that code inherit the energy factor.

---

**`equipment`** (one row per vehicle per site)
```sql
id, site_id FK, equipment_id INT,
mc_code FK → equipment_catalog,
department_id VARCHAR,
annual_miles FLOAT,         -- override: use if no telematics
driving_hours FLOAT,        -- annual driving hours
```
`annual_miles` and `driving_hours` act as fallbacks when telematics data is not available. A site with 30 vehicles but no GPS data can still be analyzed using fleet-average mileage assumptions populated in these columns.

---

**`equipment_usage`** (monthly telematics — one row per vehicle per month)
```sql
id, equipment_id FK,
year INT, month INT,
miles FLOAT, driving_hours FLOAT, days_utilized INT,
UNIQUE(equipment_id, year, month)
```
This is the source of truth for energy demand calculations when real GPS data is available. The 12-month trailing average of miles × `energy_per_mile` produces the annual energy estimate. Dividing by driving hours yields the average kW draw during operation.

---

**`chargers`** (one row per charger/circuit at a site)
```sql
id, site_id FK, project_id FK nullable,
kw FLOAT,
breaker_size INT,           -- amps
voltage INT, phase_count INT,
port_count INT DEFAULT 1,   -- EVSE ports on this circuit
handle_type VARCHAR,        -- J1772, CCS, CHAdeMO, NACS
manufacturer VARCHAR, model VARCHAR, serial VARCHAR,
date_installed DATE,        -- NULL = planned, populated = installed
```
`date_installed` being NULL is how the system distinguishes a planned charger from an installed one. This single-field convention drives the installed vs. planned split in `ChargerCapacitySection`. It is simple and it works — keep it from the start.

The kW threshold distinguishing overnight L2 (≤19 kW) from fast DC (>19 kW) is baked into the capacity analysis. If starting over, consider making that threshold a configurable constant rather than a magic number in the component.

---

**`site_priority_scores`** (materialized cache — recalculated on demand)
```sql
site_id PK FK, weight_profile_id FK,
composite_score FLOAT,
vehicle_count_score FLOAT,
annual_miles_score FLOAT,
electrical_headroom_score FLOAT,
charger_gap_score FLOAT,
project_readiness_score FLOAT,
energy_demand_score FLOAT,
data_completeness_score FLOAT,
investigation_urgency FLOAT,
needs_survey BOOLEAN,
calculated_at TIMESTAMP
```
Build this table from day one. The priority ranking — which sites to work on next — is the operational payoff of the entire data collection effort. Having a cached, recalculable score table available early would have shortened the path from "we have the data" to "we know what to do with it."

---

**`site_priority_weights`** (scoring configuration)
```sql
id, name VARCHAR,
vehicle_count_w, annual_miles_w, electrical_headroom_w,
charger_gap_w, project_readiness_w, energy_demand_w, data_completeness_w,
created_at, updated_at
```
Seed with a "Default" profile. Allow multiple named profiles so different stakeholders (budget-driven vs. demand-driven) can configure their own ranking model without overwriting each other.

---

**`projects`, `project_steps`, `project_status`** (multi-project workflow)  
These are useful but secondary. Build them after the capacity and priority features are working. The project tracking tables have the right shape — the main lesson is not to over-engineer the workflow at the start. A project is just a named sequence of steps, and a site is at one step in each project it belongs to.

---

**`departments`** (district/unit → site mapping)  
Useful for filtering and reporting but not for the core calculations. Build this table when you need to filter the priority list by district. The auto-mapping from fleet department codes to site IDs is valuable but only needed after equipment import.

---

### 3.2 What the Greenfield Schema Does Not Need at First

These were built and they have value, but they are not on the critical path to the two core features:

- **`files` / `site_files`** — Document storage is useful but not core to capacity analysis. Add it when the team needs to attach permits and electrical drawings to sites.
- **GeoJSON import / fuzzy name matching** — Necessary for bulk site loading, but not for the core feature. If starting with a small site list, manual entry is fine.
- **Authentication (Authelia OIDC)** — Essential for production but adds setup complexity for development. The opt-in toggle that was built is the right approach: off by default, on for deployment. The original Azure AD / MSAL implementation was replaced in May 2026 with a self-hosted Authelia OIDC provider (see §10).

---

## 4. Greenfield API Design

### 4.1 Shape the API Around the Two Features

The two key computation endpoints that everything else feeds:

**Charger Capacity Analysis**
```
GET /api/sites/{id}/equipment/energy
→ {
    peak_concurrent_kwh_8hr: float,   // for overnight L2 scenario
    peak_concurrent_kwh_2hr: float,   // for fast-charge scenario
    total_annual_kwh: float,
    vehicle_count: int,
    period_label: string              // e.g. "Jan–Dec 2022"
  }

GET /api/sites/{id}/chargers
→ [{id, kw, port_count, date_installed, ...}]

# ChargerCapacitySection computes the gap client-side from these two responses.
# In a greenfield build, consider a combined endpoint:
GET /api/sites/{id}/capacity-analysis
→ {
    energy: {...},
    chargers: [...],
    overnight: { required_kw, installed_kw, planned_kw, gap_kw },
    fast:      { required_kw, installed_kw, planned_kw, gap_kw }
  }
```

**Available Electrical Capacity**
```
GET /api/services/{id}/capacity
→ {
    theoretical_kw: float,    // from breaker amps × voltage × √phase × PF
    peak_bill_kw: float,      // max monthly peak kW from last 12 bills
    available_kw: float       // theoretical - peak_bill
  }
```

If these two endpoints exist and return correct numbers, the system is delivering its core value.

### 4.2 Route Organization

The pattern that emerged — all site-scoped routes under `/api/sites/{id}/...`, plus standalone blueprints for cross-site resources like `/api/priorities`, `/api/vehicles` — is clean and should be designed in from the start:

```
/api/sites                    Site CRUD, map data, metrics
/api/sites/{id}/services      Meter management
/api/sites/{id}/equipment     Vehicle assignment
/api/sites/{id}/equipment/energy  Energy demand summary
/api/sites/{id}/chargers      Charger inventory
/api/sites/{id}/capacity-analysis  Combined analysis (greenfield addition)
/api/services/{id}/bills      Monthly utility billing
/api/services/{id}/capacity   Electrical capacity calculation
/api/services/{id}/electrical-profile  plan_gen integration
/api/priorities/scores        Site priority ranking
/api/priorities/investigation Sites needing data collection
/api/priorities/recalculate   Trigger score refresh
/api/vehicles                 Cross-site vehicle query / management
/api/catalog                  MC code / equipment category reference
/api/projects                 Project and workflow management
```

### 4.3 Service Layer

Keep the service layer between routes and ORM models. Routes parse and validate HTTP inputs, services contain business logic, models define schema. This was applied consistently in the final version and made testing possible. In a greenfield build, establish this three-layer pattern at the first endpoint, not after a dozen route handlers have inline SQL.

---

## 5. Greenfield Frontend Design

### 5.1 The Two Views That Matter Most

**Site Detail Page** — Everything about one site: its meters and their available capacity, its vehicles and their energy demand, its chargers and the gap. This should be the first page built after the data model is set up.

The `ChargerCapacitySection` component that emerged is the right abstraction: it takes `siteId`, `peakConcurrentKwh`, `vehicleCount`, and `hours` as props, fetches charger data itself, and renders the installed/planned/required comparison. This clean component boundary was found through iteration; in a greenfield build, design for this interface from the start.

**Priority Dashboard** — The ranked list of all sites with their composite scores, filterable by district, with a second tab for sites that need a site-survey visit. This is where the data collection effort pays off: you can answer "where do we go next?" from this single screen.

### 5.2 Page Map (Minimum Viable Set)

Start with only these pages:

| Route | Purpose |
|-------|---------|
| `/` | Map view: all sites, color-coded by priority score or project status |
| `/sites` | Site list with basic filtering |
| `/sites/:id` | Site detail: capacity analysis (the core feature) |
| `/priorities` | Priority dashboard: ranked sites + investigation list |

Add these when the core features are stable:

| Route | Purpose |
|-------|---------|
| `/projects` | Project tracking and workflow |
| `/vehicles` | Cross-site vehicle search and management |
| `/catalog` | MC code and energy category management |
| `/chargers` | Cross-site charger inventory |

Defer until there is a real need:

| Route | Purpose |
|-------|---------|
| `/financial` | Cost tracking and budget rollup |
| `/departments` | Department-to-site mapping management |
| `/import` | GeoJSON and fleet file import tools |

### 5.3 Component Architecture Lessons

**`ChargerCapacitySection` is the right pattern.** A self-contained component that owns its own data fetching for chargers, accepts pre-calculated energy demand as a prop (since that is computed at the page level and shared with other components), and encapsulates the overnight vs. fast-charge distinction. The key prop interface:

```js
<ChargerCapacitySection
  siteId={site.id}
  peakConcurrentKwh={energyData.peak_concurrent_kwh_8hr}  // pre-computed upstream
  vehicleCount={energyData.vehicle_count}
  hours={8}                                                // 8 = overnight, 2 = fast
/>
```

In a greenfield build, design the energy summary endpoint to return `peak_concurrent_kwh_8hr` and `peak_concurrent_kwh_2hr` directly so that the page-level component can pass them down without recalculating.

**`ServicesSection` with capacity display** should be adjacent to the charger capacity section in the layout. The user needs to see both: "here is what the vehicles need" and "here is what the electrical service can provide" on the same screen, without navigating away. If available capacity is below required kW, that immediately signals a utility upgrade is needed before chargers can be installed.

**Do not build the map first.** The Leaflet map is visually impressive and was useful for site navigation, but it does not deliver the core analytical value. In a greenfield build, start with the list view and site detail page. Add the map after the data model and capacity calculations are working.

---

## 6. The Priority Scoring Model — Design It Early

The biggest retrospective lesson is that the priority scoring model (`site_priority_scores`) should be designed in from the beginning, not treated as a Phase 1 addition. Here is why:

Every data collection decision — which sites to survey first, which meters to enter, which fleet files to import — is implicitly a prioritization decision. Without an explicit scoring model, those decisions are made ad hoc, based on whoever asked last or which sites were easiest to access. With the model in place, the data collection effort can be directed at exactly the sites where the gap between need and available data is largest.

### 6.1 The Scoring Dimensions Are Correct

The seven-dimension model that was built reflects what the program actually cares about:

1. **Vehicle count** — How many vehicles need to be charged here?
2. **Annual miles driven** — How intensively are they used?
3. **Electrical headroom** — How much capacity is available without upgrades?
4. **Charger gap** — How many vehicles have no charger assigned?
5. **Project readiness** — Is this site already in an active installation project?
6. **Energy demand** — What is the projected total kWh demand?
7. **Data completeness** — Do we have enough information to act on this site?

The insight that dimension 7 (data completeness) should be **inverted** for the investigation list — turning "missing data" from a penalty into a signal of where to go collect data — is the most operationally useful design decision in the scoring model. It directly answers the field question: "where should I drive next?"

### 6.2 Seed the `equipment_categories` Table First

The energy demand calculation (`energy_per_mile × annual_miles`) is only as good as the `energy_per_mile` values in the category table. In the current system, these values were added gradually and some categories still have null values. In a greenfield build, populate all category energy factors before importing any vehicles. Use published EPA EV efficiency values as starting estimates and refine from telematics data.

---

## 7. Data Import Strategy — What to Prioritize

Starting from nothing, import data in this order. Each step unlocks new capability:

1. **Site list** — Import from DGS/Caltrans GeoJSON or CSV. Even a partial list with just names and coordinates lets the map work.

2. **Equipment categories and catalog** — Seed `equipment_categories` with all known category codes and their `energy_per_mile` values. Import `equipment_catalog` MC code mappings. This unlocks energy demand calculations for any vehicle.

3. **Fleet list (equipment)** — Import vehicles per site from FleetList.csv. After steps 1–2, every imported vehicle immediately has an energy demand estimate via its MC code → category → energy_per_mile chain.

4. **Utility service data** — For each site: enter at least one service record with `main_breaker_amps`, `voltage`, and `phase_count`. This unlocks the `theoretical_kw` calculation.

5. **Utility bills** — Enter 12 months of bills for each service. This unlocks `available_kw` and completes the electrical capacity picture.

6. **Telematics** — Import GovGeotab monthly utilization CSVs. This replaces fleet-average mile assumptions with real vehicle usage, improving the energy demand accuracy. Run the priority model recalculation after each telematics import.

7. **Charger inventory** — Record existing chargers (installed or planned) per site. This populates the gap analysis.

At each step, the priority dashboard can be recalculated to show which sites have moved up or down the ranking as new data arrives.

---

## 8. Integration Points — Keep Them Simple

Two integrations proved valuable enough to maintain:

**plan_gen** — The `/api/services/{id}/electrical-profile` endpoint exports a site's electrical service data in the format the NEC design tool needs for panel schedules. This is a simple read-only export that takes a few lines to implement and saves the engineer the manual transcription step every time a new design project is started. Keep it.

**MCP knowledge base** — The `mcp_sync_service` writes natural-language summaries of site data (capacity, vehicle count, charger gap, priority score) to the pgvector knowledge base so that VS Code Copilot can answer questions like "which District 7 sites have enough headroom for 10 DCFC chargers?" The delete-then-ingest pattern (delete all chunks for a source before re-ingesting) prevents the stale-data duplication problem that would otherwise make search results unreliable. Keep the pattern, not just the code.

---

## 9. Summary — The Greenfield Blueprint

| Layer | Decision |
|-------|---------|
| **Database** | 8 core tables from day one: `sites`, `services`, `utility_bills`, `equipment_categories`, `equipment_catalog`, `equipment`, `equipment_usage`, `chargers`. Add `site_priority_scores` and `site_priority_weights` in the same migration. |
| **First API endpoint** | `GET /api/sites/{id}/capacity-analysis` — returns energy demand + charger inventory + capacity gap in one response |
| **Second API endpoint** | `GET /api/services/{id}/capacity` — available electrical capacity |
| **First page built** | Site Detail: meters (available capacity) + vehicles (energy demand) + chargers (gap) |
| **Second page built** | Priority Dashboard: ranked site list + investigation list |
| **Scoring model** | Seed `site_priority_weights` with Default profile at startup; recalculate after every bulk import |
| **Frontend components** | `ChargerCapacitySection` with `hours` prop (8 = overnight, 2 = fast); `ServicesSection` with capacity display — both visible on the same site detail screen |
| **Import order** | Sites → Categories → Fleet → Services → Bills → Telematics → Chargers |
| **Defer** | GeoJSON import tool, authentication, file storage, financial tracking — after the core analysis is working |
| **Never build first** | The map. It is a navigation aid, not an analysis tool. |

The two outputs that matter — required kW from vehicles and available kW from the service — should be visible side by side on a single screen, updated as data is collected, with the priority dashboard telling you exactly which sites to work on next to close the gap between what you know and what you need to know.

---

*This document reflects the application as built through May 2026. It is intended as a guide for rebuilding, refactoring, or extending the system with full knowledge of what the final product looks like.*

---

## 10. Post-April 2026 Addendum — Authentication Migration & Self-Service Registration

### 10.1 Azure AD → Authelia OIDC Migration

The original authentication stack (Azure AD / MSAL) was replaced in May 2026 with **Authelia**, a self-hosted identity provider running on the same server as the application. The functional change for users is minimal — a login page is still presented before accessing the app — but the operational implications are significant:

- **No Microsoft tenant dependency.** User accounts are managed in a local `users_database.yml` file. There is no IT ticket required to add a user.
- **PKCE-only flow.** The frontend uses `oidc-client-ts` / `react-oidc-context` with the authorization code + PKCE flow. No client secret is stored anywhere in the application.
- **`prompt: 'login'` on every sign-in.** This version of Authelia does not publish an `end_session_endpoint` in its discovery document, so server-side session termination on logout is not possible via the standard OIDC mechanism. The workaround is to always pass `prompt: 'login'` so that Authelia requires credentials even when its own session cookie is still valid. Sign-out clears the local token only.
- **CORS requires both `endpoints` and `allowed_origins`.** The `allowed_origins_from_client_redirect_uris: true` flag alone does not enable cross-origin token exchange. An explicit `allowed_origins` list is required.
- **`post_logout_redirect_uris` crashes this Authelia version.** Do not include it in the client registration block.

If rebuilding from scratch with this stack, register the OIDC client as `public: true` (no secret), use `pkce_challenge_method: S256`, and put both the production hostname and `http://localhost:3000` in `redirect_uris` from the start.

### 10.2 Self-Service User Registration

> **Superseded (May 2026) — see §10.3.** Self-service registration was removed when the
> authentication backend was migrated to Active Directory. The implementation is documented
> below for reference; the code path is still present but the UI entry points (Register
> button, `/register` page link) have been removed.

Because Authelia manages users in a local YAML file, it is straightforward to implement self-service registration: collect credentials, hash with argon2id (same parameters Authelia uses), write the entry into `users_database.yml` after email verification, and the user can log in immediately.

**Key implementation decisions:**

- **Email verification gate.** Credentials are stored in a `pending_registrations` PostgreSQL table until the user clicks the link. The entry expires after 24 hours (`REGISTRATION_TOKEN_TTL`). This prevents the YAML file from being polluted with unverified accounts.
- **argon2id parameters must exactly match Authelia's defaults.** If they differ, Authelia will fail to verify the password. The values are: `memory=131072, iterations=3, parallelism=4, hash_len=32, salt_len=16, type=ID`. These are baked into `registration_service.py`; if Authelia's config changes them, the service must be updated to match.
- **Thread lock on YAML writes.** `users_database.yml` is a flat file with no row-level locking. A `threading.Lock` in `registration_service.py` serializes concurrent writes within a single process. This is sufficient for the expected registration volume.
- **SMTP is optional.** If `SMTP_HOST` is not set, the verification link is printed to the Flask log. This makes local testing and initial deployment possible before mail infrastructure is configured.
- **Flask process must have write access to the YAML file.** Authelia owns the file; share group ownership: `sudo chown authelia:<flask-user> /etc/authelia/users_database.yml && sudo chmod 660 ...`.

**Schema addition:** `pending_registrations` table — `id`, `username` (unique), `email` (unique), `display_name`, `password_hash` (argon2id, ready to write to YAML), `token` (indexed), `created_at`. Run `flask db migrate && flask db upgrade` to create it.

**Greenfield recommendation:** If building a new application on Authelia from the start, include the `pending_registrations` migration and the registration flow in the initial schema. Self-managed identity without a Microsoft dependency is an operational simplification that pays off immediately.

---

### 10.3 Active Directory / LDAP Migration (May 2026)

Once IT provisioned the service account `svc-EVI`, the Authelia file backend was replaced with the AD/LDAP backend. This was the intended end-state from the start; the file backend was always a temporary measure while awaiting credentials.

**What changed in `deploy/authelia/configuration.yml`:**
- `authentication_backend.file:` block replaced with `authentication_backend.ldap:`
- Implementation: `activedirectory`; address: `ldaps://SVGCCTDC1.ct.dot.ca.gov:636`
- Bind user: `CN=svc-EVI,OU=Service Accounts,OU=Users,OU=zAdmin,DC=ct,DC=dot,DC=ca,DC=gov`
- `users_filter`: `(&({username_attribute}={input})(objectClass=user))`
- `attributes.username`: `sAMAccountName` — this is what becomes the OIDC `sub` claim
- `password_reset.disable: true` — password reset is managed by IT/AD, not Authelia
- `tls.trusted_cert` removed — not a valid Authelia 4.39 key; the DOT root CA is trusted system-wide via `update-ca-trust`

**OIDC subject clarification:** Authelia issues UUIDs as the OIDC `sub`; this is not the AD `sAMAccountName`. The API now supports pre-assigning roles by AD `sAMAccountName` and matches it against the signed `preferred_username` claim. Existing role rows keyed by `sub` remain supported.

**Service account DN:** The exact DN must be verified with `ldapsearch` or `dsquery` before deployment. The OU path (`OU=Service Accounts,OU=Users,OU=zAdmin`) is non-standard and would not be guessable from the domain alone.

**Self-service registration:** Removed. The Register button was removed from the header and hamburger menu. The `/api/admin/users` endpoint was updated to return users from the `user_roles` table instead of reading from `users_database.yml`. The username field in the Admin panel was changed from a `<select>` (populated from the old file database) to a free-text `<input>` where an admin types the `sAMAccountName` directly.

**Role pre-assignment:** Roles can be assigned before a user's first login using their AD `sAMAccountName`. The Flask API matches that value against the signed OIDC `preferred_username` claim. Authelia's `sub` is a UUID and remains supported for existing role rows.

**Operational notes:**
- Password resets go through IT / AD self-service portal — Authelia cannot reset AD passwords.
- Account lockout (`regulation:` block) still applies: 5 failed attempts → 10-minute ban. This is enforced at the Authelia layer before any AD bind attempt.
- The `users_database.yml` file is no longer read at runtime but can be kept as a fallback configuration reference.
- `password_policy.standard` in the Authelia config is now redundant (AD enforces its own policy), but leaving it does no harm.
