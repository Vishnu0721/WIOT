import { config, RealtimeEvent } from './config.js'

const ALLOWED_EVENTS = new Set(Object.values(RealtimeEvent))

/**
 * Broadcast an internal notify payload to Socket.IO rooms.
 * SOLID: transport (io) is injected — easy to swap Redis adapter later.
 */
export function createBroadcaster(io) {
  return {
    /**
     * @param {{ event: string, payload?: object, deviceId?: string|null, rooms?: string[] }} message
     */
    publish(message) {
      const event = message.event
      if (!ALLOWED_EVENTS.has(event)) {
        const error = new Error(`Unsupported event: ${event}`)
        error.statusCode = 400
        throw error
      }

      const rooms = new Set(message.rooms ?? [])
      rooms.add(config.orgRoom)
      if (message.deviceId) {
        rooms.add(`device:${message.deviceId}`)
      }

      const envelope = {
        event,
        at: new Date().toISOString(),
        deviceId: message.deviceId ?? null,
        payload: message.payload ?? {},
      }

      for (const room of rooms) {
        io.to(room).emit(event, envelope)
        io.to(room).emit('realtime.event', envelope)
      }

      return {
        deliveredRooms: [...rooms],
        envelope,
      }
    },
  }
}
