import type { ComponentProps } from 'react'
import { ScrollArea } from '@/components/ui/scroll-area'
import { cn } from '@/lib/utils'

export function CodeBlock({ className, children, ...props }: ComponentProps<'pre'>) {
  return (
    <div className="my-1 rounded-lg border border-border bg-muted p-1.5">
      <ScrollArea className="max-h-48" viewportClassName="p-2">
        <pre
          className={cn('font-mono text-xs break-words whitespace-pre-wrap', className)}
          {...props}
        >
          {children}
        </pre>
      </ScrollArea>
    </div>
  )
}
