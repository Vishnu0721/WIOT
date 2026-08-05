import { createContext } from 'react'
import type { AppServices } from '@/services/interfaces'

export const ServicesContext = createContext<AppServices | null>(null)
