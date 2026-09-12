import { fail, ok, UserRole, type ServiceResponse, type User } from '@/domain/types'
import type { IUserService } from '@/services/interfaces'
import { delay } from '@/services/mock/data'
import {
  listMockPortalUsers,
  removeMockPortalUser,
} from '@/services/mock/MockAuthService'

export class MockUserService implements IUserService {
  async listUsers(): Promise<ServiceResponse<User[]>> {
    await delay()
    return ok(listMockPortalUsers())
  }

  async deleteUser(
    userId: string,
  ): Promise<ServiceResponse<{ id: string; email: string; deleted: boolean }>> {
    await delay()
    const target = listMockPortalUsers().find((user) => user.id === userId)
    if (!target) return fail('NOT_FOUND', 'User not found.')
    if (target.role !== UserRole.Viewer) {
      return fail('FORBIDDEN', 'Only Viewer accounts can be removed.')
    }
    const removed = removeMockPortalUser(userId)
    if (!removed) return fail('NOT_FOUND', 'User not found.')
    return ok({ id: userId, email: target.email, deleted: true })
  }
}
