import { useCallback, useEffect, useMemo, useState } from 'react'
import { UserRole, ok, type User } from '@/domain/types'
import { useAuth } from '@/app/providers/useAuth'
import { useServices } from '@/app/providers/useServices'
import { useAsyncResource } from '@/shared/hooks/useAsyncResource'
import { AsyncBoundary } from '@/shared/ui/AsyncBoundary'
import { PageHeader } from '@/shared/ui/PageHeader'
import { BackToDevices } from '@/shared/ui/BackToDevices'
import {
  AccountSettingsPanel,
  type AccountSection,
} from '@/features/settings/AccountSettingsPanel'
import { CepRulesPanel } from '@/features/settings/CepRulesPanel'
import { DeviceActionsCatalogPanel } from '@/features/settings/DeviceActionsCatalogPanel'
import { UserDirectory } from '@/features/settings/UserDirectory'

type SettingsSection =
  | AccountSection
  | 'users'
  | 'cep'
  | 'actions'
  | 'ops'

const ACCOUNT_SECTIONS = [
  'profile',
  'admin-email',
  'password',
  'branding',
] as const satisfies readonly AccountSection[]

function isAccountSection(section: SettingsSection): section is AccountSection {
  return (ACCOUNT_SECTIONS as readonly string[]).includes(section)
}

function parseSection(hash: string, isAdmin: boolean): SettingsSection {
  const raw = hash.replace(/^#/, '').replace(/^settings-/, '')
  const allowed: SettingsSection[] = isAdmin
    ? [
        'profile',
        'admin-email',
        'password',
        'branding',
        'users',
        'cep',
        'actions',
        'ops',
      ]
    : ['profile', 'password']
  if (allowed.includes(raw as SettingsSection)) {
    return raw as SettingsSection
  }
  return 'profile'
}

function syncHash(section: SettingsSection) {
  const hash = `#settings-${section}`
  if (window.location.hash !== hash) {
    window.history.replaceState(null, '', `${window.location.pathname}${hash}`)
  }
}

export function SettingsPage() {
  const { hasRole, mustChangePassword } = useAuth()
  const isAdmin = hasRole(UserRole.Admin)
  const { users } = useServices()
  const query = useAsyncResource(
    () =>
      isAdmin
        ? users.listUsers()
        : Promise.resolve(ok([] as User[])),
    [users, isAdmin],
    { invalidateOn: isAdmin ? (['users'] as const) : [] },
  )

  const [section, setSection] = useState<SettingsSection>(() => {
    if (typeof window === 'undefined') return 'profile'
    if (mustChangePassword) return 'password'
    return parseSection(window.location.hash, isAdmin)
  })

  const applySection = useCallback(
    (next: SettingsSection, rewriteHash: boolean) => {
      const resolved =
        mustChangePassword && next !== 'password' ? 'password' : next
      setSection(resolved)
      if (rewriteHash) syncHash(resolved)
    },
    [mustChangePassword],
  )

  useEffect(() => {
    if (mustChangePassword) {
      applySection('password', true)
      return
    }
    const next = parseSection(window.location.hash, isAdmin)
    applySection(next, true)
  }, [isAdmin, mustChangePassword, applySection])

  useEffect(() => {
    function onHash() {
      if (mustChangePassword) {
        applySection('password', true)
        return
      }
      applySection(parseSection(window.location.hash, isAdmin), true)
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [isAdmin, mustChangePassword, applySection])

  const selectSection = useCallback(
    (next: SettingsSection) => {
      if (mustChangePassword && next !== 'password') return
      applySection(next, true)
    },
    [applySection, mustChangePassword],
  )

  const nav = useMemo(() => {
    const account = [
      { id: 'profile' as const, label: 'Profile' },
      ...(isAdmin
        ? [{ id: 'admin-email' as const, label: 'Admin email' }]
        : []),
      { id: 'password' as const, label: 'Password' },
      ...(isAdmin
        ? [{ id: 'branding' as const, label: 'Branding' }]
        : []),
    ].filter((item) => !mustChangePassword || item.id === 'password')

    const org =
      isAdmin && !mustChangePassword
        ? [
            { id: 'users' as const, label: 'Users & roles' },
            { id: 'cep' as const, label: 'CEP rules' },
            { id: 'actions' as const, label: 'Device actions' },
          ]
        : []
    const reference =
      isAdmin && !mustChangePassword
        ? [{ id: 'ops' as const, label: 'Ops notes' }]
        : []
    return { account, org, reference }
  }, [isAdmin, mustChangePassword])

  return (
    <div className="settings-page">
      <PageHeader
        title="Settings"
        description="Account and portal controls."
        actions={mustChangePassword ? null : <BackToDevices />}
      />

      <div className="settings-shell">
        <aside className="settings-nav" aria-label="Settings">
          <p className="settings-nav__group">Account</p>
          {nav.account.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`settings-nav__item${
                section === item.id ? ' is-active' : ''
              }`}
              aria-current={section === item.id ? 'page' : undefined}
              onClick={() => selectSection(item.id)}
            >
              {item.label}
            </button>
          ))}
          {nav.org.length > 0 ? (
            <>
              <p className="settings-nav__group">Organization</p>
              {nav.org.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`settings-nav__item${
                    section === item.id ? ' is-active' : ''
                  }`}
                  aria-current={section === item.id ? 'page' : undefined}
                  onClick={() => selectSection(item.id)}
                >
                  {item.label}
                </button>
              ))}
            </>
          ) : null}
          {nav.reference.length > 0 ? (
            <>
              <p className="settings-nav__group">Reference</p>
              {nav.reference.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={`settings-nav__item${
                    section === item.id ? ' is-active' : ''
                  }`}
                  aria-current={section === item.id ? 'page' : undefined}
                  onClick={() => selectSection(item.id)}
                >
                  {item.label}
                </button>
              ))}
            </>
          ) : null}
        </aside>

        <div className="settings-main">
          {isAccountSection(section) ? (
            <AccountSettingsPanel section={section} />
          ) : null}

          {section === 'users' && isAdmin ? (
            <section className="panel panel--settings">
              <div className="panel__header">
                <div>
                  <p className="panel__eyebrow">Organization</p>
                  <h2 className="panel__title">Users & roles</h2>
                  <p className="panel__subtitle">
                    Registered portal accounts. Admins can remove Viewer
                    accounts.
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
                loadingLabel="Loading users..."
              >
                {(list) => <UserDirectory users={list} />}
              </AsyncBoundary>
            </section>
          ) : null}

          {section === 'cep' && isAdmin ? <CepRulesPanel /> : null}
          {section === 'actions' && isAdmin ? (
            <DeviceActionsCatalogPanel />
          ) : null}

          {section === 'ops' && isAdmin ? (
            <section className="panel panel--settings">
              <div className="panel__header">
                <div>
                  <p className="panel__eyebrow">Reference</p>
                  <h2 className="panel__title">Ops notes</h2>
                  <p className="panel__subtitle">
                    Webhook channel and CEP metric coverage — read-only
                    guidance.
                  </p>
                </div>
              </div>
              <div className="settings-ops-grid">
                <article className="settings-ops-card">
                  <div className="settings-ops-card__head">
                    <h3>Webhook channel</h3>
                    <span className="badge badge--webhook">Webhook</span>
                  </div>
                  <p>
                    Primary Restart / OTA / RDP / shell actions run from the
                    Devices list expand panel. Use Advanced commands only for
                    the full webhook queue and history. OTA needs an HTTPS host
                    the agent allow-lists; RDP requires the agent to allow-list{' '}
                    <code>rdp_reset</code>.
                  </p>
                </article>
                <article className="settings-ops-card">
                  <div className="settings-ops-card__head">
                    <h3>Evaluated metrics</h3>
                  </div>
                  <p>
                    CEP rules can use these fleet signals today. Threads, apps,
                    network, and RDP are shown on devices but are not CEP
                    metrics yet.
                  </p>
                  <div className="settings-ops-metrics">
                    {['CPU %', 'Memory %', 'Offline seconds'].map((item) => (
                      <span key={item} className="settings-ops-metric">
                        {item}
                      </span>
                    ))}
                  </div>
                </article>
              </div>
            </section>
          ) : null}
        </div>
      </div>
    </div>
  )
}
