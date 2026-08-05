import { useMemo, type ReactNode } from 'react'
import type { AppServices } from '@/services/interfaces'
import { createMockServices } from '@/services/createServices'
import { ServicesContext } from '@/app/providers/ServicesContext'

interface ServicesProviderProps {
  children: ReactNode
  services?: AppServices
}

export function ServicesProvider({
  children,
  services,
}: ServicesProviderProps) {
  const value = useMemo(() => services ?? createMockServices(), [services])

  return (
    <ServicesContext.Provider value={value}>
      {children}
    </ServicesContext.Provider>
  )
}
