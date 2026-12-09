import type { ReactNode } from 'react'
import { buttonVariants } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { AppAgents } from './AppAgents'
import { AppInfo } from './AppInfo'
import { AppSettings } from './AppSettings'
import { BrandMark } from './BrandMark'

export function AppRail({ projectsPage = false, children, utilities }: {
  projectsPage?: boolean
  children: ReactNode
  utilities?: ReactNode
}) {
  return (
    <nav
      aria-label="App navigation"
      className={cn(
        'flex flex-col items-center gap-2 border-r border-border bg-sidebar px-2 py-2 max-[599px]:flex-row max-[599px]:border-r-0 max-[599px]:border-b',
        projectsPage && 'sticky top-0 z-10 h-dvh max-[599px]:h-auto',
      )}
    >
      <a
        href="#/projects"
        aria-label="Projects"
        aria-current={projectsPage ? 'page' : undefined}
        title="Projects"
        className={cn(buttonVariants({ variant: 'ghost', size: 'icon' }), 'text-primary hover:text-primary')}
      >
        <BrandMark className="size-7" />
      </a>
      <div className="flex flex-col items-center gap-1 max-[599px]:flex-row">
        {children}
      </div>
      <div className="mt-auto flex flex-col items-center gap-1 max-[599px]:mt-0 max-[599px]:ml-auto max-[599px]:flex-row">
        <AppSettings />
        <AppAgents />
        {utilities}
        <AppInfo />
      </div>
    </nav>
  )
}
