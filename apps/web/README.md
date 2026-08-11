# wIoT Web Portal

Responsive React portal for fleet monitoring, alerts, CEP rules, and device commands.

Works with **mock services** by default, or live API when `VITE_USE_API=true` (see `.env.example`).

## Run locally

```bash
npm install
# copy .env.example → .env and set VITE_USE_API=true for live API
npm run dev
```

Open `http://127.0.0.1:5173` (prefer `127.0.0.1` over `localhost` with the Vite API proxy).

## Demo accounts

- Admin: `admin@wiot.app` / `wiot-demo`
- Viewer: `viewer@wiot.app` / `wiot-demo`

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
  services/      # interfaces + mock / HTTP implementations
  features/      # domain UI (devices, alerts, settings, commands)
  pages/         # route screens (lazy-loaded)
  shared/        # hooks, formatters, reusable UI
  styles/        # light theme tokens + layout + portal
scripts/
  smoke.ts       # reliability checks (mock path)
```

## Notes

- Assistant page is **data-backed** fleet Q&A (devices/alerts), not a generative LLM.
- Live fleet data requires `services/api` + Atlas (`MONGODB_URI`). See repo-root `docs/STABILITY.md`.
