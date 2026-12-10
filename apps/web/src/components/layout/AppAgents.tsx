import { useState } from 'react'
import { Activity, Copy, Plug, Terminal } from 'lucide-react'
import { toast } from 'sonner'
import { useMcpStatus } from '@/api/hooks'
import { CodeBlock } from '@/components/common/CodeBlock'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { cn } from '@/lib/utils'

const accessLabels = {
  read_only: 'Read only',
  write: 'Read and write',
  destructive: 'Read, write, and delete',
}

type AccessMode = keyof typeof accessLabels
const accessModes = Object.keys(accessLabels) as AccessMode[]

function isLoopbackOrigin(value: string) {
  try {
    const url = new URL(value)
    return url.protocol === 'http:' &&
      (url.hostname === 'localhost' || url.hostname === '[::1]' || /^127(?:\.\d{1,3}){3}$/.test(url.hostname)) &&
      !url.username && !url.password && url.pathname === '/' && !url.search && !url.hash &&
      url.port !== '0'
  } catch {
    return false
  }
}

export function AppAgents() {
  const [mode, setMode] = useState<AccessMode>('read_only')
  const [origin, setOrigin] = useState(() => {
    const current = window.location.origin
    return import.meta.env.PROD && isLoopbackOrigin(current) ? current : ''
  })
  const { data, unavailable } = useMcpStatus()
  const connections = !unavailable && data ? data.read_only + data.write + data.destructive : 0
  const active = connections ? data?.active ?? 0 : 0
  const recent = connections ? data?.recent ?? 0 : 0
  const status = unavailable ? 'Unavailable' : !data ? 'Checking…' : active ? 'Working'
    : recent ? 'Recently active' : connections ? 'Connected' : 'Disconnected'
  const url = origin.trim()
  const validOrigin = !url || isLoopbackOrigin(url)
  const args = ['mcp']
  if (validOrigin && url) args.push('--url', new URL(url).origin)
  if (mode !== 'read_only') args.push('--allow-write')
  if (mode === 'destructive') args.push('--allow-destructive')
  const config = JSON.stringify({ mcpServers: { 'operad-studio': { command: 'operad', args } } }, null, 2)

  async function copyConfig() {
    try {
      await navigator.clipboard.writeText(config)
      toast.success('MCP configuration copied')
    } catch {
      toast.error('Could not copy. Select the configuration text to copy it manually.')
    }
  }

  return (
    <Dialog>
      <DialogTrigger
        render={<Button variant="ghost" size="icon" />}
        className="relative"
        aria-label={`Agents (${status})`}
        title={`Agents · ${status}`}
      >
        {active ? <Activity className="text-primary" aria-hidden /> : <Plug aria-hidden />}
        {connections > 0 && (
          <span aria-hidden className={cn(
            'absolute top-1 right-1 size-2 rounded-full bg-primary ring-2 ring-sidebar',
            active > 0 && 'motion-safe:animate-pulse',
            !active && !recent && 'bg-emerald-500',
          )} />
        )}
      </DialogTrigger>
      <DialogContent className="flex max-h-[calc(100dvh-2rem)] flex-col gap-0 p-0 sm:max-w-lg">
        <DialogHeader className="flex-row items-start gap-3 border-b px-5 py-4 pr-14">
          <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-muted text-muted-foreground">
            <Plug className="size-4" aria-hidden />
          </div>
          <div className="min-w-0">
            <DialogTitle>MCP agents</DialogTitle>
            <DialogDescription>Connect a local agent to Operad Studio.</DialogDescription>
          </div>
        </DialogHeader>
        <ScrollArea className="min-h-0 flex-1" viewportClassName="min-w-0! space-y-5 px-5 py-4">
          <section className="rounded-lg border bg-muted/30 p-3" aria-label="Connection status">
            <div className="flex items-center justify-between gap-3" role="status">
              <div>
                <h3 className="font-medium">Live connections</h3>
                {!unavailable && data && (
                  <p className="text-xs text-muted-foreground">
                    {connections ? `${connections} connected${active ? ` · ${active} working` : ''}` : 'No agents connected'}
                  </p>
                )}
              </div>
              <Badge variant={active ? 'default' : 'secondary'}>{status}</Badge>
            </div>
            {connections > 0 && data && (
              <dl className="mt-3 grid grid-cols-3 gap-2 border-t pt-3 text-xs text-muted-foreground">
                {accessModes.map((access) => (
                  <div key={access} className="flex flex-col gap-0.5">
                    <dt>{accessLabels[access]}</dt>
                    <dd className="text-sm font-medium text-foreground tabular-nums">{data[access]}</dd>
                  </div>
                ))}
              </dl>
            )}
          </section>
          <section className="grid gap-3" aria-labelledby="agents-setup">
            <h3 id="agents-setup" className="flex items-center gap-2 font-medium">
              <Terminal className="size-4 text-muted-foreground" aria-hidden /> Client setup
            </h3>
            <div className="grid gap-1.5">
              <Label htmlFor="agents-access">Access for this configuration</Label>
              <Select value={mode} onValueChange={(value) => { if (value) setMode(value) }} items={accessLabels}>
                <SelectTrigger id="agents-access" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {accessModes.map((access) => <SelectItem key={access} value={access}>{accessLabels[access]}</SelectItem>)}
                </SelectContent>
              </Select>
              {mode === 'destructive' && (
                <p className="text-xs text-destructive">Allows permanent deletion and artifact cleanup.</p>
              )}
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="agents-origin">Studio API origin <span className="text-muted-foreground">(optional)</span></Label>
              <Input
                id="agents-origin"
                placeholder="http://127.0.0.1:8000"
                autoComplete="off"
                spellCheck={false}
                value={origin}
                onChange={(event) => setOrigin(event.target.value)}
                aria-invalid={!validOrigin}
                aria-describedby="agents-origin-help"
              />
              <p id="agents-origin-help" className={cn('text-xs', validOrigin ? 'text-muted-foreground' : 'text-destructive')}>
                {validOrigin ? 'Leave blank to use port 8000.' : 'Enter a local HTTP origin, without a path.'}
              </p>
            </div>
            {validOrigin && <CodeBlock aria-label="MCP client configuration">{config}</CodeBlock>}
          </section>
        </ScrollArea>
        <DialogFooter className="items-start gap-3 border-t px-5 py-3 sm:items-center sm:justify-between">
          <p className="max-w-xs text-xs text-muted-foreground">
            Paste into your MCP client. If needed, replace <code>operad</code> with the full launcher path.
          </p>
          <Button type="button" size="sm" className="shrink-0" disabled={!validOrigin} onClick={() => void copyConfig()}>
            <Copy aria-hidden /> Copy configuration
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
