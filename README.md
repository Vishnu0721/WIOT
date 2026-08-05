# wIoT

Centralized device monitoring and remote management platform. Planned domain: [wiot.app](https://wiot.app).

## Repository layout

| Path | Purpose |
|------|---------|
| `apps/web` | Part 1 — Unified Web Portal (React) |
| Agent / API | Part 2 — deferred |

## Part 1 status

**Phase A** — foundation complete  
**Phase B** — core screens complete  
**Phase C** — harden complete (skeletons, responsive/a11y polish, lazy charts/routes, smoke checks)

## Quick start (portal)

```bash
cd apps/web
npm install
npm run dev
```

Open the printed local URL (usually `http://localhost:5173`).

### Demo login

| Email | Password | Role |
|-------|----------|------|
| `admin@wiot.app` | `wiot-demo` | admin |
| `viewer@wiot.app` | `wiot-demo` | viewer |

### Useful commands

```bash
cd apps/web
npm run dev      # start local server
npm run build    # typecheck + production build
npm run preview  # serve production build
npm run lint     # lint source
```
