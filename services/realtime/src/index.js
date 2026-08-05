import { config } from './config.js'
import { createRealtimeApp } from './server.js'

const { httpServer } = createRealtimeApp()

httpServer.listen(config.port, () => {
  console.log(`wIoT realtime listening on http://127.0.0.1:${config.port}`)
})

function shutdown(signal) {
  console.log(`Received ${signal}, shutting down realtime…`)
  httpServer.close(() => {
    process.exit(0)
  })
  setTimeout(() => process.exit(1), 5000).unref()
}

process.on('SIGINT', () => shutdown('SIGINT'))
process.on('SIGTERM', () => shutdown('SIGTERM'))
