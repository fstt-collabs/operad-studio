import { createContext, useContext } from 'react'

export type LandingActions = { openCreate: () => void }

export const LandingActionsContext = createContext<LandingActions | null>(null)

export function useLandingActions(): LandingActions {
  const actions = useContext(LandingActionsContext)
  if (!actions) throw new Error('Landing actions are only available on the projects page')
  return actions
}
