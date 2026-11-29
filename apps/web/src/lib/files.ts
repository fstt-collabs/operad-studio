export function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

export function formatRelative(value: string | null): string {
  if (!value) return 'Waiting to start'
  const elapsed = Date.now() - new Date(value).getTime()
  if (!Number.isFinite(elapsed)) return 'Unknown date'
  const minutes = Math.floor(elapsed / 60_000)
  if (minutes < 1) return 'Just now'
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

export function isTextPreview(name: string): boolean {
  return /\.(csv|tsv|txt|json|jsonl|md|log|yaml|yml)$/i.test(name)
}

export function isVisualArtifact(kind: string): boolean {
  return /plot|chart|image|visual/i.test(kind)
}

export function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result !== 'string') {
        reject(new Error('Could not read the selected file'))
        return
      }
      const comma = reader.result.indexOf(',')
      if (comma < 0) {
        reject(new Error('Could not encode the selected file'))
        return
      }
      resolve(reader.result.slice(comma + 1))
    }
    reader.onerror = () => reject(reader.error ?? new Error('Could not read the selected file'))
    reader.readAsDataURL(file)
  })
}

export function readBlobAsDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') resolve(reader.result)
      else reject(new Error('Could not read the artifact preview'))
    }
    reader.onerror = () => reject(reader.error ?? new Error('Could not read the artifact preview'))
    reader.readAsDataURL(blob)
  })
}

export async function readTextPreview(url: string, limit = 64 * 1024): Promise<{ content: string; truncated: boolean }> {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`Could not load preview (${response.status})`)
  const content = await response.text()
  return { content: content.slice(0, limit), truncated: content.length > limit }
}
