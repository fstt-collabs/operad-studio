import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Copy, Plug } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { CodeBlock } from '@/components/common/CodeBlock'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

const accessLabels = {
  read_only: 'Read only',
  write: 'Read and write',
  destructive: 'Read, write, and delete',
}

type AccessMode = keyof typeof accessLabels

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
  const { data, isError } = useQuery({
    queryKey: ['mcp-status'],
    queryFn: api.mcpStatus,
    refetchInterval: 4_000,
    retry: false,
  })
  const unavailable = isError || (data !== undefined && data.protocol !== 2)
  const connected = !unavailable && !!data && data.read_only + data.write + data.destructive > 0
  const status = unavailable ? 'Unavailable' : !data ? 'Checking…' : connected ? 'Connected' : 'Disconnected'
  const url = origin.trim()
  const validOrigin = !url || isLoopbackOrigin(url)
  const args = ['mcp']
  if (validOrigin && url) args.push('--url', new URL(url).origin)
  if (mode !== 'read_only') args.push('--allow-write')
  if (mode === 'destructive') args.push('--allow-destructive')
  const config = JSON.stringify({ mcpServers: { 'operad-studio': { command: 'operad', args } } }, null, 2)

  return (
    <Dialog>
      <DialogTrigger
        render={<Button variant="ghost" size="icon" />}
        className="relative"
        aria-label={`Agents (${status})`}
        title={`Agents · ${status}`}
      >
        <Plug aria-hidden />
        {connected && (
          <span aria-hidden className="absolute top-1 right-1 size-2 rounded-full bg-primary ring-2 ring-sidebar" />
        )}
      </DialogTrigger>
      <DialogContent className="max-h-[85dvh] overflow-y-auto sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Agents</DialogTitle>
          <DialogDescription>Connect a local agent to this Studio using MCP.</DialogDescription>
        </DialogHeader>
        <div className="flex items-center justify-between gap-3 text-sm" role="status">
          <span>MCP bridge</span>
          <Badge variant={connected ? 'default' : 'secondary'}>{status}</Badge>
        </div>
        {connected && data && (
          <dl className="divide-y divide-border text-sm">
            <div className="flex justify-between gap-3 py-2"><dt>Read-only connections</dt><dd>{data.read_only}</dd></div>
            <div className="flex justify-between gap-3 py-2"><dt>Write-enabled connections</dt><dd>{data.write}</dd></div>
            <div className="flex justify-between gap-3 py-2"><dt>Deletion-enabled connections</dt><dd>{data.destructive}</dd></div>
          </dl>
        )}
        <div className="grid gap-3 border-t pt-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-medium">Client setup</h3>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!validOrigin}
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(config)
                  toast.success('MCP configuration copied')
                } catch {
                  toast.error('Could not copy. Select the configuration text to copy it manually.')
                }
              }}
            >
              <Copy aria-hidden />
              Copy config
            </Button>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="agents-access">Access for this configuration</Label>
            <Select value={mode} onValueChange={(value) => { if (value) setMode(value) }} items={accessLabels}>
              <SelectTrigger id="agents-access" className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="read_only">{accessLabels.read_only}</SelectItem>
                <SelectItem value="write">{accessLabels.write}</SelectItem>
                <SelectItem value="destructive">{accessLabels.destructive}</SelectItem>
              </SelectContent>
            </Select>
            {mode === 'destructive' && (
              <p className="text-destructive">Allows permanent deletion and artifact cleanup.</p>
            )}
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="agents-origin">Studio API origin (optional)</Label>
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
            <p id="agents-origin-help" className={validOrigin ? 'text-muted-foreground' : 'text-destructive'}>
              {validOrigin ? 'Leave blank to use port 8000. In development, enter the API origin.' : 'Enter a local HTTP origin, without a path.'}
            </p>
          </div>
          {validOrigin && <CodeBlock aria-label="MCP client configuration">{config}</CodeBlock>}
          <p className="text-xs text-muted-foreground">
            Paste into your MCP client. Use the full launcher path if the client cannot find <code>operad</code>.
          </p>
        </div>
      </DialogContent>
    </Dialog>
  )
}
