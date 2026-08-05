import express from 'express'
import { createServer } from 'node:http'
import { Server } from 'socket.io'
import { config } from './config.js'
import { verifyAccessToken } from './auth.js'
import { createBroadcaster } from './broadcaster.js'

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
      },
    })
  })

  /**
   * Internal notify endpoint — called by FastAPI after writes.
   * Protected by shared notify key (not end-user JWT).
   */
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
      const result = broadcaster.publish({
        event: req.body?.event,
        payload: req.body?.payload,
        deviceId: req.body?.deviceId ?? null,
        rooms: Array.isArray(req.body?.rooms) ? req.body.rooms : undefined,
      })
      res.json({ ok: true, data: result })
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
  })

  return { app, httpServer, io, broadcaster }
}

function extractBearer(header) {
  if (!header || typeof header !== 'string') return null
  const [scheme, token] = header.split(' ')
  if (scheme?.toLowerCase() !== 'bearer' || !token) return null
  return token
}
