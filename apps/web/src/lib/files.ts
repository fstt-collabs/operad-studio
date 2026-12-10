export function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

export function isTextPreview(name: string): boolean {
  return /\.(csv|tsv|tab|txt|json|jsonl|md|log|yaml|yml)$/i.test(name)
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

export async function readTextPreview(url: string, signal: AbortSignal): Promise<{ content: string; truncated: boolean }> {
  const limit = 64 * 1024
  const response = await fetch(`${url}?preview=true`, { signal })
  if (!response.ok) throw new Error(`Could not load preview (${response.status})`)
  const bytes = new Uint8Array(await response.arrayBuffer())
  const truncated = bytes.length > limit
  const content = new TextDecoder().decode(bytes.subarray(0, limit), { stream: truncated })
  return { content, truncated }
}
export function downloadBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = name.replace(/[\\/:*?"<>|]/g, '_')
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
}
