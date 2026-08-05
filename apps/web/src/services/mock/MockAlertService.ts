import { fail, ok, type Alert, type ServiceResponse } from '@/domain/types'
import type { IAlertService } from '@/services/interfaces'
import { delay, mockAlerts } from '@/services/mock/data'

export class MockAlertService implements IAlertService {
  private alerts: Alert[] = mockAlerts.map((alert) => ({ ...alert }))

  async listAlerts(): Promise<ServiceResponse<Alert[]>> {
    await delay()
    return ok(this.alerts.map((alert) => ({ ...alert })))
  }

  async acknowledgeAlert(alertId: string): Promise<ServiceResponse<Alert>> {
    await delay()
    const alert = this.alerts.find((entry) => entry.id === alertId)
    if (!alert) {
      return fail('ALERT_NOT_FOUND', `Alert "${alertId}" was not found.`)
    }
    alert.acknowledged = true
    return ok({ ...alert })
  }
}
