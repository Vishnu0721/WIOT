# Device actions catalog (API defaults)

Source of truth for **server-side** gating (Phase 4). Keep in sync with:

`apps/web/src/config/device-actions.json`

Admin overrides are stored separately (`portal_device_actions`) and merged at
runtime. `commandType` is never overridden.

## Platform defaults

| Command | Windows | Linux | Notes |
|---------|---------|-------|-------|
| restart | yes | yes | Requires capability `restart` when agent reports capabilities |
| ota | yes | yes | Capability `ota` |
| rdp_reset | **yes** | no | Capability `rdp` |
| execute_shell | yes | yes | Capability `shell` |
| start_process | yes | yes | Capability `process` |
| free_cpu | yes | yes | Capability `free_cpu` |
| shutdown | yes* | yes* | Present but **enabled=false** by default |

\* Enable via Settings → Device actions catalog.

## Legacy vs capabilities

- Device **without** `capabilities` → platform / excludes / enabled / role only
  (current fleets keep working).
- Device **with** `capabilities` map:
  - Explicit `false` → command denied
  - Explicit `true` → capability satisfied
  - **Missing** key → denied for **admin-only** actions; allowed for
    viewer-safe actions (`adminOnly: false`, e.g. Reset RDP / Free CPU) so
    partial agent maps do not drop safe commands on refresh
  - UI and API use the **same** rules (no client-only sticky caps)
- Per-device denials use `excludeDeviceIds` (Settings → Command policy matrix)

## Non-catalog commands

Process control commands used from device detail (stop / suspend / resume /
set priority) are **not** in this JSON; they keep existing API validation only.
