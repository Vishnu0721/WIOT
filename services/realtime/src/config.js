import dotenv from 'dotenv'

dotenv.config()

function required(name, fallback) {
  const value = process.env[name] ?? fallback
  if (!value) {
    throw new Error(`Missing required env: ${name}`)
  }
  return value
}

export const config = {
  port: Number(process.env.WIOT_REALTIME_PORT ?? 8010),
  secretKey: required('WIOT_SECRET_KEY', 'change-me-phase1-dev-secret-key'),
  jwtAlgorithm: process.env.WIOT_JWT_ALGORITHM ?? 'HS256',
  notifyKey: required(
    'WIOT_REALTIME_NOTIFY_KEY',
    'wiot-realtime-notify-dev-key',
  ),
  orgRoom: process.env.WIOT_ORG_ROOM ?? 'org:default',
  corsOrigins: (process.env.WIOT_CORS_ORIGINS ?? 'http://localhost:5173')
    .split(',')
    .map((value) => value.trim())
    .filter(Boolean),
}

/** Event names kept stable for portal Phase 4 wiring. */
export const RealtimeEvent = {
  DEVICE_UPDATED: 'device.updated',
  TELEMETRY_BATCH: 'telemetry.batch',
  ALERT_ACKNOWLEDGED: 'alert.acknowledged',
  ALERT_CREATED: 'alert.created',
  COMMAND_UPDATED: 'command.updated',
}
