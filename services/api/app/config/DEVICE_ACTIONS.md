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
- Device **with** `capabilities` map → each `requiresCapabilities` key must be
  `true` or the command is rejected by the API (not only hidden in the UI).

## Non-catalog commands

Process control commands used from device detail (stop / suspend / resume /
set priority) are **not** in this JSON; they keep existing API validation only.
