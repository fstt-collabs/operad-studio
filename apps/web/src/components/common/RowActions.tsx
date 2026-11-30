import type { ReactNode } from 'react'
import { Ellipsis } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { cn } from '@/lib/utils'

type RowActionsProps = {
  label: string
  children: ReactNode
  variant?: 'ghost' | 'outline'
  triggerClassName?: string
  contentClassName?: string
}

/** The standard row "more actions" menu used across cards, lists and chrome. */
export function RowActions({
  label,
  children,
  variant = 'ghost',
  triggerClassName,
  contentClassName,
}: RowActionsProps) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            size="icon-sm"
            variant={variant}
            className={triggerClassName}
            aria-label={label}
            title={label}
          />
        }
      >
        <Ellipsis />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className={cn('w-44', contentClassName)}>
        {children}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
