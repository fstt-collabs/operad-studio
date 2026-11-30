import { api } from '@/api/client'
import type { DataFileInfo } from '@/api/types'
import { ContentPreview } from '@/components/common/ContentPreview'
import { EmptyState } from '@/components/common/EmptyState'
import { Button } from '@/components/ui/button'
import { DialogClose, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { formatBytes, isTextPreview } from '@/lib/files'
import { formatDateTime } from '@/lib/format'

export function FileDialog({ file, onPreview }: { file: DataFileInfo; onPreview: (file: DataFileInfo) => void }) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>{file.name}</DialogTitle>
        <DialogDescription>Added {formatDateTime(file.created_at)} {formatBytes(file.size)}</DialogDescription>
      </DialogHeader>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-2.5 gap-y-1 text-xs">
        <dt className="text-muted-foreground">Checksum</dt>
        <dd className="font-mono text-xs break-words">{file.checksum}</dd>
      </dl>
      {isTextPreview(file.name) ? (
        <ContentPreview target={{ kind: 'file', id: file.id, name: file.name }} variant="dialog" />
      ) : (
        <EmptyState variant="inline" description="This file type is best viewed by downloading it." />
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
        <Button variant="outline" onClick={() => onPreview(file)}>Show in output</Button>
        <Button render={<a href={api.dataFiles.getContentUrl(file.id)} download={file.name} />}>Download</Button>
      </DialogFooter>
    </>
  )
}
