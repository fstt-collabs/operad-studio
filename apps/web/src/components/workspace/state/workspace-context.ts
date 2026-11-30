import { createContext, useContext } from 'react'
import type { WorkspaceController } from './useWorkspaceController'

export const WorkspaceContext = createContext<WorkspaceController | null>(null)

export function useWorkspace(): WorkspaceController {
  const value = useContext(WorkspaceContext)
  if (!value) throw new Error('useWorkspace must be used inside WorkspaceProvider')
  return value
}
