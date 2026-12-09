import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { errorMessage } from './errors'
import { isTextPreview, isVisualArtifact, readBlobAsDataUrl, readTextPreview } from './files'

export type PreviewSource = {
  kind: 'file' | 'artifact'
  id: string
  name?: string
  artifactKind?: string
  pruned?: boolean
}

export type ContentPreview = {
  image: string | null
  text: string | null
  table: TableSample | null
  loading: boolean
  truncated: boolean
  error: string | null
}

export type TableSample = {
  columns: { index: number; name: string }[]
  rows: { number: number; values: string[] }[]
  columnCount: number
  rowCount: number
}

const empty: ContentPreview = { image: null, text: null, table: null, loading: false, truncated: false, error: null }
const imageTypes = new Map([
  ['png', 'image/png'],
  ['jpg', 'image/jpeg'],
  ['jpeg', 'image/jpeg'],
  ['gif', 'image/gif'],
  ['webp', 'image/webp'],
  ['svg', 'image/svg+xml'],
])

function previewKey(target: PreviewSource | null): string {
  return target ? `${target.kind}:${target.id}:${target.name ?? ''}:${target.artifactKind ?? ''}` : ''
}

/** Loads a file or artifact for display, shared by the output panel and dialogs. */
export function useContentPreview(target: PreviewSource | null): ContentPreview {
  const key = previewKey(target)
  const [loaded, setLoaded] = useState<{ key: string; target: PreviewSource | null; value: ContentPreview }>({
    key: '',
    target: null,
    value: empty,
  })

  useEffect(() => {
    // Same target object: already loaded (or already failed for it). A new
    // target object with the same key is a re-selection and retries.
    if (!target || (loaded.key === key && loaded.target === target)) return
    const source = target
    const request = new AbortController()
    const url = source.kind === 'file'
      ? api.dataFiles.getContentUrl(source.id)
      : api.artifacts.getContentUrl(source.id)
    const name = source.name ?? ''
    const extension = name.match(/\.([^.]+)$/)?.[1].toLowerCase() ?? ''
    const imageType = imageTypes.get(extension)
    const visual = imageType
      || (source.kind === 'artifact' && isVisualArtifact(`${source.artifactKind ?? ''} ${name}`))

    async function run() {
      try {
        let value: ContentPreview
        if (extension === 'csv' || extension === 'tsv' || extension === 'tab') {
          const format = extension === 'csv' ? 'csv' : 'tsv'
          const response = await fetch(`${url}?table=${format}`, { signal: request.signal })
          if (!response.ok) throw new Error(response.status === 422
            ? 'This table contains an invalid or oversized record.'
            : `Could not load preview (${response.status})`)
          const table: TableSample = await response.json()
          value = { ...empty, table }
        } else if (visual) {
          const response = await fetch(url, { signal: request.signal })
          if (!response.ok) throw new Error(`Could not load preview (${response.status})`)
          const blob = await response.blob()
          const image = await readBlobAsDataUrl(imageType ? blob.slice(0, blob.size, imageType) : blob)
          value = { ...empty, image }
        } else if ((source.kind === 'artifact' && source.artifactKind !== 'dataset.export') || isTextPreview(name)) {
          const result = await readTextPreview(url, request.signal)
          value = { ...empty, text: result.content, truncated: result.truncated }
        } else {
          value = empty
        }
        if (!request.signal.aborted) setLoaded({ key, target: source, value })
      } catch (err) {
        if (request.signal.aborted) return
        const message = errorMessage(err, 'Could not load preview')
        setLoaded({ key, target: source, value: { ...empty, error: message } })
      }
    }
    void run()
    return () => request.abort()
  }, [key, loaded.key, loaded.target, target])

  if (loaded.key === key) return loaded.value
  return target ? { ...empty, loading: true } : empty
}
