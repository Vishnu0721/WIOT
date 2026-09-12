import { useState } from 'react'
import type { User } from '@/domain/types'
import { UserRole } from '@/domain/types'
import { useServices } from '@/app/providers/useServices'
import { invalidateResources } from '@/shared/lib/resourceBus'

interface UserDirectoryProps {
  users: User[]
}

export function UserDirectory({ users }: UserDirectoryProps) {
  const { users: userService } = useServices()
  const [busyId, setBusyId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function removeViewer(user: User) {
    if (user.role !== UserRole.Viewer) return
    const confirmed = window.confirm(
      `Remove viewer “${user.displayName}” (${user.email})? They will no longer be able to sign in.`,
    )
    if (!confirmed) return

    setBusyId(user.id)
    setError(null)
    const result = await userService.deleteUser(user.id)
    setBusyId(null)
    if (!result.ok) {
      setError(result.error.message)
      return
    }
    invalidateResources('users')
  }

  return (
    <div className="list-wrap">
      {error ? (
        <div className="auth-error" role="alert" style={{ marginBottom: '0.75rem' }}>
          {error}
        </div>
      ) : null}
      <table className="table">
        <thead>
          <tr>
            <th>Name</th>
            <th>Email</th>
            <th>Role</th>
            <th>Joined</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {users.map((user) => (
            <tr key={user.id}>
              <td>
                <strong>{user.displayName}</strong>
              </td>
              <td>{user.email}</td>
              <td>
                <span
                  className={`badge badge--role-${user.role === UserRole.Admin ? 'admin' : 'viewer'}`}
                >
                  {user.role}
                </span>
              </td>
              <td>{new Date(user.createdAt).toLocaleDateString()}</td>
              <td>
                {user.role === UserRole.Viewer ? (
                  <button
                    type="button"
                    className="auth-text-btn"
                    disabled={busyId === user.id}
                    onClick={() => void removeViewer(user)}
                  >
                    {busyId === user.id ? 'Removing…' : 'Remove'}
                  </button>
                ) : (
                  <span className="table__meta">—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
