# wIoT Web Portal

Responsive React portal for fleet monitoring, alerts, CEP rules, and device commands.

Works with the **live API by default**. Browser mock devices only when `VITE_USE_API=false` (see `.env.example` / `.env.development`).

## Will it match my local machine?

Yes for **this UI and client logic** after `git pull` / clone of the same commit.

You still need a running **`services/api`** (and Atlas URI for real devices). Secrets and `.env` files are **not** in git — configure them locally (see repo-root `README.md`).

Prefer **`http://127.0.0.1:5173`** over `localhost` with the Vite API proxy.

## Run locally

```bash
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. Run `services/api` with Atlas configured for real agent devices.

## Demo accounts

- Admin: `admin@wiot.app` / `Admin@1233`
- Viewer: `viewer@wiot.app` / `Viewer@123`

(With Mongo, users live in Atlas `portal_users`; passwords may already differ if changed in your environment.)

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
  domain/        # pure types + helpers (incl. device action catalog)
  services/      # interfaces + mock / HTTP implementations
  features/      # domain UI (devices, alerts, settings, commands)
  pages/         # route screens (lazy-loaded)
  shared/        # hooks, formatters, reusable UI
  styles/        # light theme tokens + layout + portal + home
  config/        # device-actions.json (keep in sync with API config)
scripts/
  smoke.ts       # reliability checks (mock path)
```

## Notes

- **Devices** is the signed-in home: expand cards for day-to-day commands; Advanced opens webhook tools.
- **Settings → Device Action Catalog** is a per-device allow list (searchable). Shutdown is retired from that catalog.
- Admin email change lives under **Settings → Profile**.
- Auth pages (`/login`, register, forgot) are locked to the viewport on desktop (no empty bottom scroll).
- Live fleet data requires `services/api` + Atlas (`MONGODB_URI`). Teammate secrets: see **Share with teammates** in the repo-root `README.md`.
