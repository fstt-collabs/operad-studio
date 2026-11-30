import type { ReactNode } from 'react'

export function Stat({ icon, value, label }: { icon: ReactNode; value: ReactNode; label: string }) {
  return (
    <span className="flex items-center gap-1 text-xs text-muted-foreground">
      {icon}
      <strong className="font-semibold text-foreground">{value}</strong>
      {label}
    </span>
  )
}
