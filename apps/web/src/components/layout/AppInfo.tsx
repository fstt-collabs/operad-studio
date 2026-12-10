import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { CircleArrowUp, Info } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { useHealth } from '@/hooks/useHealth'
import { cn } from '@/lib/utils'

const updateInterval = 10 * 60_000
const seenUpdates = new Set<string>()

export function AppInfo() {
  const { health, offline } = useHealth()
  const [open, setOpen] = useState(false)
  const { data: update } = useQuery({
    queryKey: ['updates'],
    queryFn: api.updates,
    enabled: health !== null && !offline,
    refetchInterval: (query) => query.state.data?.status === 'disabled' ? false : updateInterval,
    staleTime: updateInterval,
    retry: false,
    meta: { silent: true },
  })
  const available = update?.status === 'available'
  const version = available ? update.version : null
  const title = offline ? 'API offline' : version ? `Update available: ${version}` : 'About Operad Studio'

  useEffect(() => {
    if (!version || offline || seenUpdates.has(version)) return
    seenUpdates.add(version)
    const seenKey = 'operad:last-notified-update'
    try {
      if (localStorage.getItem(seenKey) === version) return
      localStorage.setItem(seenKey, version)
    } catch {
      // The in-memory set still deduplicates when browser storage is unavailable.
    }
    toast.info(`Operad Studio ${version} is available`, {
      id: `operad-update-${version}`,
      action: {
        label: 'Release notes',
        onClick: () => window.dispatchEvent(new Event('operad:show-release-notes')),
      },
    })
  }, [version, offline])

  useEffect(() => {
    const showNotes = () => setOpen(true)
    window.addEventListener('operad:show-release-notes', showNotes)
    return () => window.removeEventListener('operad:show-release-notes', showNotes)
  }, [])

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger
        render={<Button variant="ghost" size="icon" />}
        aria-label={offline || version ? `About Operad Studio (${title})` : title}
        title={title}
        className={cn(offline ? 'text-destructive' : version && 'text-primary')}
      >
        {version && !offline ? <CircleArrowUp aria-hidden /> : <Info aria-hidden />}
      </DialogTrigger>
      <DialogContent className={cn('max-h-[90dvh] overflow-y-auto', version ? 'sm:max-w-lg' : 'sm:max-w-sm')}>
        <DialogHeader>
          <DialogTitle>About Operad Studio</DialogTitle>
          <DialogDescription>Application and local API details.</DialogDescription>
        </DialogHeader>
        <dl className="divide-y divide-border text-sm">
          <div className="flex justify-between gap-3 py-2"><dt className="text-muted-foreground">Version</dt><dd>{health?.version ?? 'Unavailable'}</dd></div>
          <div className="flex justify-between gap-3 py-2"><dt className="text-muted-foreground">API status</dt><dd>{offline ? 'Offline' : health ? 'Connected' : 'Connecting…'}</dd></div>
        </dl>
        {version && !offline && (
          <section className="grid gap-2 text-sm" aria-label="Release notes">
            <h3 className="font-semibold">What’s new in {version}</h3>
            {update?.notes && (
              <div className="max-h-[40dvh] overflow-y-auto whitespace-pre-wrap wrap-anywhere rounded-md border p-3">
                {update.notes}
              </div>
            )}
            {update?.url && (
              <a href={update.url} target="_blank" rel="noreferrer" className="w-fit text-primary underline underline-offset-4">
                View release on GitHub
              </a>
            )}
            <p className="text-muted-foreground">Stop the app, then run <code>operad update</code> in your terminal.</p>
          </section>
        )}
        {!offline && update?.status === 'unavailable' && (
          <p className="text-sm text-muted-foreground">{update.message}</p>
        )}
        <a href="/api/docs" target="_blank" rel="noreferrer" className="w-fit text-sm text-primary underline underline-offset-4">API documentation</a>
      </DialogContent>
    </Dialog>
  )
}
