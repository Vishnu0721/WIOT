import { config } from './config.js'
import { createRealtimeApp } from './server.js'

const { httpServer } = createRealtimeApp()

httpServer.listen(config.port, () => {
  console.log(`wIoT realtime listening on http://127.0.0.1:${config.port}`)
})
