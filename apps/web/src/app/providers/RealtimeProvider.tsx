import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { io, type Socket } from 'socket.io-client'
import { useAuth } from '@/app/providers/useAuth'
import { isApiModeEnabled } from '@/services/http/apiClient'
import { invalidateResources, type ResourceKey } from '@/shared/lib/resourceBus'

type RealtimeStatus = 'disabled' | 'connecting' | 'connected' | 'error'

interface RealtimeContextValue {
  status: RealtimeStatus
}

const RealtimeContext = createContext<RealtimeContextValue | null>(null)

const DEFAULT_REALTIME_URL = 'http://127.0.0.1:8010'

const EVENT_RESOURCES: Record<string, ResourceKey[]> = {
  'device.updated': ['devices', 'device'],
  'telemetry.batch': ['devices', 'device'],
  'alert.created': ['alerts', 'devices'],
  'alert.acknowledged': ['alerts', 'devices'],
  'command.updated': ['commands', 'device'],
}

function getRealtimeUrl(): string {
  const raw = import.meta.env.VITE_REALTIME_URL as string | undefined
  return (raw?.trim() || DEFAULT_REALTIME_URL).replace(/\/$/, '')
}

function isRealtimeEnabled(): boolean {
  const flag = String(import.meta.env.VITE_REALTIME_ENABLED ?? 'true').toLowerCase()
  if (flag === 'false' || flag === '0' || flag === 'no') return false
  return isApiModeEnabled()
}

interface RealtimeProviderProps {
  children: ReactNode
}

export function RealtimeProvider({ children }: RealtimeProviderProps) {
  const { session, isAuthenticated } = useAuth()
  const [status, setStatus] = useState<RealtimeStatus>('disabled')

  useEffect(() => {
    if (!isRealtimeEnabled() || !isAuthenticated || !session?.token) {
      setStatus('disabled')
      return
    }

    let closed = false
    setStatus('connecting')

    const socket: Socket = io(getRealtimeUrl(), {
      auth: { token: session.token },
      transports: ['websocket', 'polling'],
      reconnection: true,
      reconnectionAttempts: Infinity,
      reconnectionDelay: 1000,
      reconnectionDelayMax: 8000,
      timeout: 10000,
      autoConnect: true,
    })

    function onReady() {
      if (!closed) setStatus('connected')
    }

    function onConnectError() {
      if (!closed) setStatus('error')
    }

    function onDisconnect() {
      if (!closed) setStatus('connecting')
    }

    function onEnvelope(envelope: { event?: string } | undefined) {
      const eventName = envelope?.event
      if (!eventName) return
      const keys = EVENT_RESOURCES[eventName]
      if (keys?.length) {
        invalidateResources(...keys)
      }
    }

    socket.on('realtime.ready', onReady)
    socket.on('connect', onReady)
    socket.on('connect_error', onConnectError)
    socket.on('disconnect', onDisconnect)

    // Generic envelope covers all allowed events (also emitted per-event name).
    socket.on('realtime.event', onEnvelope)

    return () => {
      closed = true
      socket.removeAllListeners()
      socket.disconnect()
    }
  }, [isAuthenticated, session?.token])

  const value = useMemo<RealtimeContextValue>(() => ({ status }), [status])

  return (
    <RealtimeContext.Provider value={value}>{children}</RealtimeContext.Provider>
  )
}

export function useRealtime(): RealtimeContextValue {
  const context = useContext(RealtimeContext)
  if (!context) {
    return { status: 'disabled' }
  }
  return context
}
