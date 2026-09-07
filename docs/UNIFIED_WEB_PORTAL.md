# wIoT Unified Web Portal

**Product overview & technical summary**

| | |
|---|---|
| **Product** | wIoT Unified Web Portal |
| **Purpose** | Centralized monitoring and remote management of OS-agent devices |
| **Version** | 0.1.0 (portal track) |
| **Document type** | Client submission — architecture & operations |
| **Last updated** | September 2026 |

**Screenshots:** Save PNG files in `docs/images/` (see §4.4 and §5). Names: `01-login.png` … `06-alerts-cep.png`.

---

## 1. Executive summary

The **wIoT Unified Web Portal** is a browser-based operations console for IT and fleet administrators. It provides a single place to:

- View enrolled Windows (and future Linux) devices and their live health metrics  
- Inspect per-device telemetry, metric history, and running processes  
- Receive and acknowledge threshold alerts  
- Configure complex event processing (CEP) rules  
- Send remote commands (restart, OTA, RDP reset, shell diagnostics, process control) through a secure backend  

The portal does **not** replace the OS agent. Agents collect data on each machine and write to **MongoDB Atlas**. The portal **reads** that shared database and **delivers commands** through a controlled API path. This separation keeps the fleet UI fast, secure, and independent of individual agent uptime.

---

## 2. What the portal is

### 2.1 In scope

| Capability | Description |
|------------|-------------|
| **Authentication** | Email/password login with JWT sessions; role-based access (Admin, Viewer) |
| **Device inventory** | Fleet list with online / degraded / offline status filters |
| **Device detail** | CPU, memory, threads, network, RDP sessions, running applications, 6-hour metric charts |
| **Alerts** | Threshold-driven alert inbox with acknowledge workflow (admin) |
| **CEP rules** | Admin-managed rules for sustained CPU, memory, or offline conditions |
| **Remote commands** | Restart, OTA update, RDP reset, execute shell, start process, free CPU, set process priority |
| **Resilience** | Disk cache and graceful degradation when Atlas is briefly unreachable |

### 2.2 Out of scope (current release)

| Item | Notes |
|------|--------|
| Linux / mobile agents in portal UI | Windows agent path is primary today |
| Multi-tenant organizations | Single-organization model |
| User self-registration / password reset UI | Demo accounts seeded; durable users in Atlas when configured |
| Direct agent telemetry ingest via portal API | Production path is agent → Atlas, not portal batch API |

---

## 3. System architecture

### 3.1 High-level diagram

```text
┌──────────────────────┐
│   OS Agent (edge)    │  Collects CPU, memory, processes, network, RDP, etc.
│   Windows / Linux    │
└──────────┬───────────┘
           │ write telemetry + register webhook
           ▼
┌──────────────────────┐
│  Agent backend       │  Ingest service (osagent branch)
│  (separate deploy)   │
└──────────┬───────────┘
           │
           ▼
┌──────────────────────┐       read fleet data
│  MongoDB Atlas       │◄─────────────────────────────┐
│  • telemetry         │                              │
│  • devices           │                              │
│  • alerts, cep_*     │                              │
│  • portal_commands   │                              │
│  • portal_users      │                              │
└──────────┬───────────┘                              │
           │                                          │
           │ poll commands / webhook                  │
           ▼                                          │
┌──────────────────────┐     JWT + REST API    ┌──────┴───────────────┐
│  Command backend     │◄────────────────────│  Portal API          │
│  (cloud, optional)   │                     │  FastAPI (services/  │
└──────────────────────┘                     │  api)                │
                                             └──────────┬───────────┘
                                                        │
                              ┌─────────────────────────┼─────────────────┐
                              │                         │                 │
                              ▼                         ▼                 ▼
                     ┌────────────────┐      ┌────────────────┐  ┌──────────────┐
                     │ Realtime       │      │ Web Portal     │  │ Local fleet  │
                     │ Socket.IO      │─────►│ React (apps/   │  │ cache        │
                     │ (optional)     │ push │ web)           │  │ (resilience) │
                     └────────────────┘      └────────────────┘  └──────────────┘
```

### 3.2 Component responsibilities

| Component | Technology | Responsibility |
|-----------|------------|----------------|
| **Web Portal** | React 19, TypeScript, Vite | User interface, routing, charts, command forms |
| **Portal API** | Python 3.11+, FastAPI | Auth, fleet reads, alerts, CEP, command queue, Render proxy |
| **Realtime gateway** | Node.js, Socket.IO | Push refresh events to browsers (optional) |
| **MongoDB Atlas** | Managed MongoDB | System of record for telemetry and portal data |
| **OS Agent** | Platform-specific | Data collection, command execution, webhook listener |
| **Command backend** | Cloud-hosted (Render) | Pull-model command routing to agents |

### 3.3 Design principles

1. **Atlas as single source of truth** — The portal displays what agents wrote to MongoDB; it does not invent device lists or process data.  
2. **Read/write separation** — Agents write; portal reads. Commands flow through authenticated API paths, never exposed admin tokens in the browser.  
3. **Fail-soft UX** — If Atlas blips, the portal shows the last successful snapshot with a clear banner instead of a blank screen.  
4. **Role-based operations** — Viewers monitor; admins manage devices, alerts, rules, and commands.

---

## 4. How it works

### 4.1 Telemetry flow (device → screen)

1. The **OS agent** on each machine collects vitals and process lists on a schedule.  
2. The **agent backend** persists documents to the Atlas `telemetry` collection. Each document includes `device_name` (hostname), `timestamp`, and metrics.  
3. The **Portal API** queries Atlas for the latest document per device and maps fields to a unified schema (supports both legacy and agent-native field names).  
4. The **Web Portal** requests data over HTTPS (JWT-protected). Device detail pages **auto-refresh every 10 seconds** while open so operators see updated snapshots without manual reload.  
5. Optionally, the **Realtime gateway** notifies browsers when fleet data changes, triggering a silent refresh.

**Important:** Running applications shown in the portal are **exactly** what the agent uploaded. The portal does not pad, cap, or synthesize process rows. If the agent sends 118 processes, the UI shows 118.

### 4.2 Command flow (operator → device)

1. An **admin** selects a command from the device menu (e.g. Restart, OTA, RDP reset) or the full webhook page.  
2. The browser sends `POST /api/v1/devices/{id}/commands` to the **Portal API** with the user’s JWT.  
3. The API validates role, device enrollment, and command payload (OTA host allow-lists, etc.).  
4. The command is recorded in **`portal_commands`** and forwarded to the **command backend** using a **server-side token** (never stored in the browser).  
5. The **agent** polls for pending commands or receives a webhook push (deployment-dependent), executes on the host, and acknowledges status.  
6. The portal shows command history and status (Queued → Dispatched → Completed / Failed).

### 4.3 Alert flow

1. An **alert evaluator** in the Portal API runs on a schedule (default ~45 seconds) when MongoDB is configured.  
2. It evaluates fleet vitals against threshold rules and CEP streak counters stored in Atlas.  
3. New alerts appear in the **Alerts** page; admins can acknowledge them.  
4. Viewers see open alerts only (read-only).

### 4.4 Authentication & roles

| Role | Permissions |
|------|-------------|
| **Admin** | Full fleet view, device rename/delete, all commands, alert acknowledge, CEP rules, user list |
| **Viewer** | Read-only fleet, metrics, apps; open alerts only |

Sessions use JWT bearer tokens. With MongoDB configured, user accounts are stored in **`portal_users`** (seeded once with demo accounts if empty). Passwords are hashed; secrets are not returned to the client.

![Login screen — email/password sign-in](images/01-login.png)

---

## 5. Portal features (user guide summary)

### 5.1 Devices

- Sortable fleet table with platform, status, CPU, memory, network latency, and last-seen time.  
- Filter chips: All, Online, Degraded, Offline.  
- Per-device **⋮ menu**: Edit name, Remove, Webhook commands, Alerts, Settings shortcuts.

![Fleet devices list — status filters and sortable table](images/02-devices.png)

### 5.2 Device detail

- **Overview** — Status badge, vitals tiles, tags.  
- **Metric history** — Last 6 hours (CPU, memory, network) as charts.  
- **Running apps** — Process name, PID, CPU %, memory (RSS MB); admin can set process priority.  
- **Refresh** — Manual refresh plus automatic 10-second polling while the page is open.

![Device detail — vitals, metric charts, and overview](images/03-device-detail.png)

![Running applications — process list with CPU and memory](images/04-running-apps.png)

### 5.3 Webhook commands (admin)

Accessible from **Devices → ⋮ → Webhook** or the dedicated webhook page:

| Command | Purpose |
|---------|---------|
| **Restart** | Reboot the device via the agent |
| **OTA update** | Deploy a versioned package (HTTPS URL + SHA-256) |
| **Reset RDP** | Restart Remote Desktop service (Windows) |
| **Execute shell** | Run an allow-listed diagnostic command |
| **Start process** | Launch an allow-listed executable |
| **Free CPU** | Terminate or suspend high-CPU processes per policy |

Process stop/suspend/resume and priority controls are also available from the running-apps table on device detail.

![Webhook commands page — restart, OTA, RDP, shell, and process controls](images/05-webhook.png)

### 5.4 Alerts & CEP

- **Alerts** — Open, acknowledged, and historical threshold notifications tied to devices.  
- **Settings → CEP rules** — Configure sustained CPU %, memory %, or offline-duration rules with severity and evaluation windows.

![Alerts inbox and CEP rules in Settings (optional)](images/06-alerts-cep.png)

---

## 6. Security model

| Area | Approach |
|------|----------|
| **Browser ↔ API** | HTTPS, JWT on all fleet endpoints |
| **Command backend token** | Stored only in Portal API environment (`WIOT_COMMAND_BACKEND_TOKEN`); never in frontend `VITE_*` variables |
| **Agent webhook auth** | Optional shared token (`WIOT_WEBHOOK_AUTH_TOKEN`) matching agent configuration |
| **CORS** | Restricted to configured portal origins |
| **OTA packages** | Portal and agent allow-list checks on package hosts |
| **Session invalidation** | Changing `WIOT_SECRET_KEY` invalidates existing JWTs (API and realtime must share the same key) |

---

## 7. Data model (Atlas collections)

| Collection | Owner | Purpose |
|------------|-------|---------|
| `telemetry` | Agent write, Portal read | Time-series vitals, running applications, device identity |
| `devices` | Agent backend | `webhook_url` and enrollment metadata |
| `alerts` | Portal API | Threshold alert records |
| `cep_rules` | Portal API | User-defined CEP rule definitions |
| `cep_streaks` | Portal API | Consecutive evaluation counters |
| `portal_commands` | Portal API | Command history and queue |
| `portal_users` | Portal API | Durable portal user accounts |
| `portal_device_aliases` | Portal API | Admin display-name overrides (agent id unchanged) |

---

## 8. Deployment overview

### 8.1 Runtime services

| Service | Default URL | Required |
|---------|-------------|----------|
| Portal API | `http://127.0.0.1:8000` | Yes |
| Web Portal | `http://127.0.0.1:5173` | Yes |
| Realtime gateway | `http://127.0.0.1:8010` | Optional |
| MongoDB Atlas | Cloud | Yes (live fleet) |

### 8.2 Configuration essentials

Operators must provide:

- **MongoDB Atlas URI** — connection string for fleet data  
- **JWT secret** — shared between API and realtime services  
- **Command backend token** — for remote command delivery (if commands are used)  

Environment files (`.env`) are **not** committed to source control. Each deployment environment maintains its own secrets.

### 8.3 Health verification

- `GET /health` — API status, Mongo reachability, realtime status  
- `GET /api/v1/diagnostics/fleet` — Admin-only fleet inventory diagnostics  
- Portal login → Devices list shows real agent hostnames from Atlas  

---

## 9. Reliability & operator experience

- **Automatic refresh** on device detail (10 s interval) keeps vitals current without manual action.  
- **Cached snapshots** when Atlas is temporarily unreachable; UI shows a “Showing cached data” banner with **Retry live**.  
- **API retries** on transient gateway errors (502/503) for read requests.  
- **Command proxy retries** for cloud backend cold starts.  
- **No dummy fleet on fresh install** — without Atlas, the device list is empty (not placeholder demo machines), avoiding confusion in client environments.

---

## 10. Current delivery status

| Area | Status |
|------|--------|
| Portal UI (light theme, responsive) | Delivered |
| JWT auth + Admin / Viewer roles | Delivered |
| Atlas fleet read (devices, metrics, apps) | Delivered |
| Device detail auto-refresh | Delivered |
| Threshold alerts + CEP UI | Delivered |
| Remote commands (restart, OTA, RDP, process ops) | Delivered |
| Realtime Socket.IO updates | Delivered (optional) |
| Durable users in Atlas | Delivered when Mongo configured |

---

## 11. Future roadmap (informative)

The following items are planned or under separate tracks and are **not** part of the current portal submission unless separately agreed:

- Linux agent parity in production fleet  
- Embedded / iOS / Android agents  
- Multi-organization tenancy  
- Full user lifecycle UI (invite, password reset)  

---

## 12. Support & references

| Resource | Location |
|----------|----------|
| Developer setup guide | Repository `README.md` |
| Stability & hardening notes | `docs/STABILITY.md` |
| Agent telemetry contract | `services/api/docs/AGENT_API_CONTRACT.md` |
| API reference (OpenAPI) | `http://<api-host>:8000/docs` when API is running |

---

## 13. Glossary

| Term | Definition |
|------|------------|
| **Agent** | Software installed on a managed device that collects telemetry and executes commands |
| **Atlas** | MongoDB Atlas — cloud database hosting fleet telemetry |
| **CEP** | Complex Event Processing — rules that fire after sustained threshold breaches |
| **JWT** | JSON Web Token — session credential after portal login |
| **OTA** | Over-the-air update — remote package deployment to a device |
| **Webhook** | HTTP endpoint on the agent used to receive remote commands |
| **Vitals** | Core health metrics: CPU, memory, threads, network latency |

---

*This document describes the wIoT Unified Web Portal as delivered in the current repository. For environment-specific URLs, credentials, and Atlas cluster details, refer to your project deployment runbook.*
