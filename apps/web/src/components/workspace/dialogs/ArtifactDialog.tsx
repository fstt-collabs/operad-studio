import { api } from '@/api/client'
import type { ArtifactInfo } from '@/api/types'
import { ContentPreview } from '@/components/common/ContentPreview'
import { Button } from '@/components/ui/button'
import { DialogClose, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { formatBytes } from '@/lib/files'

export function ArtifactDialog({ artifact, canUse, onUse, onPreview, onClose }: {
  artifact: ArtifactInfo
  canUse: boolean
  onUse: (id: string) => void
  onPreview?: () => void
  onClose: () => void
}) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>{artifact.kind} artifact</DialogTitle>
        <DialogDescription>Produced by {artifact.block} {formatBytes(artifact.size)}</DialogDescription>
      </DialogHeader>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-2.5 gap-y-1 text-xs">
        <dt className="text-muted-foreground">Artifact id</dt>
        <dd className="font-mono text-xs break-words">{artifact.id}</dd>
        <dt className="text-muted-foreground">Run</dt>
        <dd className="font-mono text-xs break-words">{artifact.run_id ?? '—'}</dd>
        <dt className="text-muted-foreground">Checksum</dt>
        <dd className="font-mono text-xs break-words">{artifact.checksum}</dd>
      </dl>
      <ContentPreview
        target={{ kind: 'artifact', id: artifact.id, name: artifact.kind, artifactKind: artifact.kind }}
        variant="dialog"
      />
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
        {onPreview && <Button variant="outline" onClick={onPreview}>Show in output</Button>}
        {canUse && <Button variant="outline" onClick={() => { onUse(artifact.id); onClose() }}>Use id in block</Button>}
        <Button render={<a href={api.artifacts.getContentUrl(artifact.id)} download={`artifact-${artifact.id}`} />}>Download</Button>
      </DialogFooter>
    </>
  )
}
