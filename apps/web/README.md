# wIoT Web Portal (Part 1)

Responsive React portal for device monitoring.

| Phase | Status |
|-------|--------|
| A — Foundation | Complete |
| B — Core screens | Complete |
| C — Harden | Complete |

## Run locally

```bash
npm install
npm run dev
```

Then open `http://localhost:5173`.

## Demo accounts

- Admin: `admin@wiot.app` / `wiot-demo`
- Viewer: `viewer@wiot.app` / `wiot-demo`

## Phase C checklist

1. Skeleton loaders appear briefly on refresh
2. Mobile: hamburger, Escape closes nav, user name visible, device cards
3. Invalid login shows a clear error
4. Unknown URL shows Page not found
5. Device detail chart loads without blocking the whole page
6. `npm run smoke` passes

## Commands

| Command | What it does |
|---------|----------------|
| `npm run dev` | Dev server with HMR |
| `npm run build` | Typecheck + production bundle |
| `npm run preview` | Preview production bundle |
| `npm run lint` | Lint with oxlint |
| `npm run typecheck` | TypeScript only |
| `npm run smoke` | Domain + mock service smoke checks |

## Architecture

```
src/
  app/           # providers, shell, routing guards
  domain/        # pure types + helpers
  services/      # interfaces + mock implementations
  features/      # domain UI (devices, alerts, settings)
  pages/         # route screens (lazy-loaded)
  shared/        # hooks, formatters, reusable UI
  styles/        # light theme tokens + layout + portal
scripts/
  smoke.ts       # Phase C reliability checks
```
