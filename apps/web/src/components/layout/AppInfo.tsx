import { Info } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { useHealth } from '@/hooks/useHealth'
import { cn } from '@/lib/utils'

export function AppInfo() {
  const { health, offline } = useHealth()

  return (
    <Dialog>
      <DialogTrigger
        render={<Button variant="ghost" size="icon" />}
        aria-label={offline ? 'About Operad Studio (API offline)' : 'About Operad Studio'}
        title={offline ? 'API offline' : 'About Operad Studio'}
        className={cn(offline && 'text-destructive')}
      >
        <Info aria-hidden />
      </DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>About Operad Studio</DialogTitle>
          <DialogDescription>Application and local API details.</DialogDescription>
        </DialogHeader>
        <dl className="divide-y divide-border text-sm">
          <div className="flex justify-between gap-3 py-2"><dt className="text-muted-foreground">Version</dt><dd>{health?.version ?? 'Unavailable'}</dd></div>
          <div className="flex justify-between gap-3 py-2"><dt className="text-muted-foreground">API status</dt><dd>{offline ? 'Offline' : health ? 'Connected' : 'Connecting…'}</dd></div>
        </dl>
        <a href="/api/docs" target="_blank" rel="noreferrer" className="w-fit text-sm text-primary underline underline-offset-4">API documentation</a>
      </DialogContent>
    </Dialog>
  )
}
