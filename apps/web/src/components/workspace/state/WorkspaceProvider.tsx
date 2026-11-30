import type { ReactNode } from 'react'
import type { WorkspaceController } from './useWorkspaceController'
import { WorkspaceContext } from './workspace-context'

export function WorkspaceProvider({ value, children }: { value: WorkspaceController; children: ReactNode }) {
  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>
}
