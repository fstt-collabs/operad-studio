import { FileUp } from 'lucide-react'
import { cn } from '@/lib/utils'

export function FileDropOverlay({ label, className }: { label: string; className?: string }) {
  return (
    <div className={cn('pointer-events-none z-40 grid place-items-center bg-background/80 p-4 backdrop-blur-sm', className)}>
      <div className="flex w-full max-w-sm flex-col items-center gap-3 rounded-xl border border-dashed border-primary bg-card p-8 text-center text-sm font-medium text-card-foreground shadow-sm">
        <FileUp aria-hidden className="size-6" />
        {label}
      </div>
    </div>
  )
}
