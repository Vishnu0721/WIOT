import type { User } from '@/domain/types'
import { UserRole } from '@/domain/types'

interface UserDirectoryProps {
  users: User[]
}

export function UserDirectory({ users }: UserDirectoryProps) {
  return (
    <div className="list-wrap">
      <table className="table">
        <thead>
          <tr>
            <th>Name</th>
            <th>Email</th>
            <th>Role</th>
            <th>Joined</th>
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
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
