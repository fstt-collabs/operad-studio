import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../api/client'
import { errorMessage } from './errors'
import { isVisualArtifact, readBlobAsDataUrl, readTextPreview } from './files'

export type PreviewSource = {
  kind: 'file' | 'artifact'
  id: string
  name?: string
  artifactKind?: string
}

export type ContentPreview = {
  image: string | null
  text: string | null
  loading: boolean
  truncated: boolean
  error: string | null
}

const empty: ContentPreview = { image: null, text: null, loading: false, truncated: false, error: null }

function previewKey(target: PreviewSource | null): string {
  return target ? `${target.kind}:${target.id}:${target.name ?? ''}:${target.artifactKind ?? ''}` : ''
}

/** Loads a file or artifact for display, shared by the output panel and dialogs. */
export function useContentPreview(target: PreviewSource | null): ContentPreview {
  const key = previewKey(target)
  const [loaded, setLoaded] = useState<{ key: string; value: ContentPreview }>({ key: '', value: empty })

  useEffect(() => {
    if (!target || loaded.key === key) return
    const source = target
    let cancelled = false
    const url = source.kind === 'file'
      ? api.dataFiles.getContentUrl(source.id)
      : api.artifacts.getContentUrl(source.id)
    const visual = source.kind === 'artifact'
      && isVisualArtifact(`${source.artifactKind ?? ''} ${source.name ?? ''}`)

    async function run() {
      try {
        let value: ContentPreview
        if (visual) {
          const response = await fetch(url)
          if (!response.ok) throw new Error(`Could not load preview (${response.status})`)
          const image = await readBlobAsDataUrl(await response.blob())
          value = { image, text: null, loading: false, truncated: false, error: null }
        } else {
          const result = await readTextPreview(url)
          value = { image: null, text: result.content, loading: false, truncated: result.truncated, error: null }
        }
        if (!cancelled) setLoaded({ key, value })
      } catch (err) {
        if (cancelled) return
        const message = errorMessage(err, 'Could not load preview')
        setLoaded({ key, value: { ...empty, error: message } })
        toast.error(message, { id: `preview-${source.kind}-${source.id}` })
      }
    }
    void run()
    return () => { cancelled = true }
  }, [key, loaded.key, target])

  if (loaded.key === key) return loaded.value
  return target ? { ...empty, loading: true } : empty
}
