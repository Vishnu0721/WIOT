import express from 'express'
import { createServer } from 'node:http'
import { Server } from 'socket.io'
import { config, RealtimeEvent } from './config.js'
import { verifyAccessToken } from './auth.js'
import { createBroadcaster } from './broadcaster.js'

const ALLOWED_EVENTS = new Set(Object.values(RealtimeEvent))

export function createRealtimeApp() {
  const app = express()
  app.use(express.json({ limit: '256kb' }))

  const httpServer = createServer(app)
  const io = new Server(httpServer, {
    cors: {
      origin: config.corsOrigins,
      methods: ['GET', 'POST'],
      credentials: true,
    },
    pingInterval: 20000,
    pingTimeout: 20000,
    connectTimeout: 10000,
    maxHttpBufferSize: 1e6,
  })

  const broadcaster = createBroadcaster(io)

  app.get('/health', (_req, res) => {
    res.json({
      ok: true,
      data: {
        status: 'ok',
        service: 'wIoT Realtime',
        connections: io.engine.clientsCount,
        orgRoom: config.orgRoom,
        version: '0.1.0',
      },
    })
  })

  app.post('/internal/notify', (req, res) => {
    const key = req.header('X-Realtime-Key')
    if (!key || key !== config.notifyKey) {
      res.status(401).json({
        ok: false,
        error: {
          code: 'REALTIME_AUTH_INVALID',
          message: 'Valid X-Realtime-Key required.',
        },
      })
      return
    }

    try {
      const messages = normalizeNotifyBody(req.body)
      const results = messages.map((message) => broadcaster.publish(message))
      res.json({
        ok: true,
        data: results.length === 1 ? results[0] : { batch: results },
      })
    } catch (error) {
      const statusCode = error.statusCode ?? 500
      res.status(statusCode).json({
        ok: false,
        error: {
          code: 'NOTIFY_FAILED',
          message: error.message ?? 'Failed to publish event.',
        },
      })
    }
  })

  app.use((error, _req, res, _next) => {
    if (error?.type === 'entity.parse.failed') {
      res.status(400).json({
        ok: false,
        error: {
          code: 'BAD_JSON',
          message: 'Request body must be valid JSON.',
        },
      })
      return
    }
    res.status(500).json({
      ok: false,
      error: {
        code: 'INTERNAL_ERROR',
        message: 'Unexpected realtime server error.',
      },
    })
  })

  io.use(async (socket, next) => {
    try {
      const token =
        socket.handshake.auth?.token ||
        extractBearer(socket.handshake.headers.authorization)

      if (!token) {
        next(new Error('AUTH_REQUIRED'))
        return
      }

      const identity = await verifyAccessToken(token)
      socket.data.user = identity
      next()
    } catch {
      next(new Error('AUTH_INVALID'))
    }
  })

  io.on('connection', (socket) => {
    const user = socket.data.user
    socket.join(config.orgRoom)
    socket.join(`user:${user.userId}`)
    socket.join(`role:${user.role}`)

    socket.emit('realtime.ready', {
      ok: true,
      userId: user.userId,
      role: user.role,
      rooms: [config.orgRoom, `user:${user.userId}`, `role:${user.role}`],
    })

    socket.on('subscribe.device', (deviceId, ack) => {
      if (typeof deviceId !== 'string' || !deviceId.trim()) {
        if (typeof ack === 'function') {
          ack({ ok: false, error: 'deviceId required' })
        }
        return
      }
      if (deviceId.trim().length > 128) {
        if (typeof ack === 'function') {
          ack({ ok: false, error: 'deviceId too long' })
        }
        return
      }
      const room = `device:${deviceId.trim()}`
      socket.join(room)
      if (typeof ack === 'function') {
        ack({ ok: true, room })
      }
    })

    socket.on('unsubscribe.device', (deviceId, ack) => {
      if (typeof deviceId === 'string' && deviceId.trim()) {
        socket.leave(`device:${deviceId.trim()}`)
      }
      if (typeof ack === 'function') {
        ack({ ok: true })
      }
    })

    socket.on('error', (err) => {
      console.warn('socket error', socket.id, err?.message ?? err)
    })
  })

  return { app, httpServer, io, broadcaster }
}

function normalizeNotifyBody(body) {
  if (!body || typeof body !== 'object') {
    const error = new Error('Notify body must be a JSON object.')
    error.statusCode = 400
    throw error
  }

  if (Array.isArray(body.events)) {
    if (body.events.length === 0) {
      const error = new Error('events array must not be empty.')
      error.statusCode = 400
      throw error
    }
    if (body.events.length > 20) {
      const error = new Error('Too many events in one notify call.')
      error.statusCode = 400
      throw error
    }
    return body.events.map((item) => validateEventMessage(item))
  }

  return [validateEventMessage(body)]
}

function validateEventMessage(message) {
  if (!message || typeof message !== 'object') {
    const error = new Error('Each event must be an object.')
    error.statusCode = 400
    throw error
  }
  if (!ALLOWED_EVENTS.has(message.event)) {
    const error = new Error(`Unsupported event: ${message.event}`)
    error.statusCode = 400
    throw error
  }
  return {
    event: message.event,
    payload: message.payload ?? {},
    deviceId: message.deviceId ?? null,
    rooms: Array.isArray(message.rooms) ? message.rooms : undefined,
  }
}

function extractBearer(header) {
  if (!header || typeof header !== 'string') return null
  const [scheme, token] = header.split(' ')
  if (scheme?.toLowerCase() !== 'bearer' || !token) return null
  return token
}
