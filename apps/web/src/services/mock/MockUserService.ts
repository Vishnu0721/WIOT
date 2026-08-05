import { ok, type ServiceResponse, type User } from '@/domain/types'
import type { IUserService } from '@/services/interfaces'
import { delay, mockUsers } from '@/services/mock/data'

export class MockUserService implements IUserService {
  async listUsers(): Promise<ServiceResponse<User[]>> {
    await delay()
    return ok(mockUsers.map((user) => ({ ...user })))
  }
}
