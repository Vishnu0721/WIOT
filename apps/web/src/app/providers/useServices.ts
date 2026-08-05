import { useContext } from 'react'
import type { AppServices } from '@/services/interfaces'
import { ServicesContext } from '@/app/providers/ServicesContext'

export function useServices(): AppServices {
  const context = useContext(ServicesContext)
  if (!context) {
    throw new Error('useServices must be used within ServicesProvider')
  }
  return context
}
