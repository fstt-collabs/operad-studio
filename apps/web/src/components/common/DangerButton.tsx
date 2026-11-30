import type { ComponentProps } from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/** Outline button that stays quiet until hovered, used for destructive actions. */
export function DangerButton({ className, ...props }: ComponentProps<typeof Button>) {
  return (
    <Button
      variant="outline"
      {...props}
      className={cn(
        'border-destructive/30 text-destructive hover:border-destructive/60 hover:bg-destructive/10 hover:text-destructive [&_svg]:text-destructive/85',
        className,
      )}
    />
  )
}
