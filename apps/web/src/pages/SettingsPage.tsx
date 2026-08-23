import { UserRole } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { PageHeader } from '@/shared/ui/PageHeader'
import { BackToDevices } from '@/shared/ui/BackToDevices'
import { CepRulesPanel } from '@/features/settings/CepRulesPanel'
import { UserDirectory } from '@/features/settings/UserDirectory'

export function SettingsPage() {
  const { session, hasRole } = useAuth()
  const isAdmin = hasRole(UserRole.Admin)
  const { users } = useServices()
  const query = useAsyncResource(() => users.listUsers(), [users])

  return (
    <div>
      <PageHeader
        title="Settings"
        description={
          isAdmin
            ? 'Organization, users, CEP rules, and admin controls.'
            : 'Your account details.'
        }
        actions={<BackToDevices />}
      />

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2 className="panel__title">Account</h2>
          </div>
        </div>
        <div className="vital-grid">
          <div className="vital-tile">
            <div className="vital-tile__label">Organization</div>
            <div className="vital-tile__value" style={{ fontSize: '1.1rem' }}>
              wIoT Demo
            </div>
          </div>
          <div className="vital-tile">
            <div className="vital-tile__label">Name</div>
            <div className="vital-tile__value" style={{ fontSize: '1.1rem' }}>
              {session?.user.displayName ?? '—'}
            </div>
          </div>
          <div className="vital-tile">
            <div className="vital-tile__label">Role</div>
            <div
              className="vital-tile__value"
              style={{ fontSize: '1.1rem', textTransform: 'capitalize' }}
            >
              {session?.user.role ?? '—'}
            </div>
          </div>
        </div>
      </section>

      {isAdmin ? (
        <>
          <section className="panel">
            <div className="panel__header">
              <div>
                <h2 className="panel__title">Users & roles</h2>
                <p className="panel__subtitle">
                  Demo accounts only — invite and password-change UI are not in
                  scope yet.
                </p>
              </div>
            </div>
            <AsyncBoundary
              isLoading={query.isLoading}
              error={query.error}
              data={query.data}
              isEmpty={query.data?.length === 0}
              emptyTitle="No users"
              emptyMessage="No organization users are registered yet."
              onRetry={query.reload}
              loadingLabel="Loading users…"
            >
              {(list) => <UserDirectory users={list} />}
            </AsyncBoundary>
          </section>

          <CepRulesPanel />

          <section className="panel">
            <div className="panel__header">
              <div>
                <h2 className="panel__title">Webhook channel</h2>
                <p className="panel__subtitle">
                  Remote commands open from Devices → ⋮ → Webhook.
                </p>
              </div>
              <span className="badge badge--webhook">Webhook</span>
            </div>
            <div className="webhook-info">
              <p>
                On the Devices list, open a row’s ⋮ menu and choose Webhook to
                send Restart, Shutdown, OTA (with package metadata), or Reset
                RDP. Advanced shell / start / free CPU live under Webhook →
                Advanced. Process actions live on device detail → Running apps.
                OTA needs an HTTPS host the agent allow-lists; RDP requires the
                agent to allow-list <code>rdp_reset</code>.
              </p>
            </div>
          </section>

          <section className="panel">
            <div className="panel__header">
              <div>
                <h2 className="panel__title">Evaluated metrics</h2>
                <p className="panel__subtitle">
                  CEP rules can use these fleet signals today. Threads, apps,
                  network, and RDP are shown on devices but are not CEP metrics
                  yet.
                </p>
              </div>
            </div>
            <div className="filters">
              {['CPU %', 'Memory %', 'Offline seconds'].map((item) => (
                <span key={item} className="filter-chip is-active">
                  {item}
                </span>
              ))}
            </div>
          </section>
        </>
      ) : null}
    </div>
  )
}
