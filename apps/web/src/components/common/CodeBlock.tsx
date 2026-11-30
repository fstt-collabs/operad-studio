import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

export function CodeBlock({ className, ...props }: ComponentProps<'pre'>) {
  return (
    <pre
      className={cn(
        'my-1 max-h-48 overflow-auto rounded-lg border border-border bg-muted p-2 font-mono text-xs break-words whitespace-pre-wrap',
        className,
      )}
      {...props}
    />
  )
}
