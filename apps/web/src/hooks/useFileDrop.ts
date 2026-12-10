import { useState, type DragEvent } from 'react'

export function useFileDrop({
  onFile, onError, disabled = false,
}: {
  onFile: (file: File) => void
  onError: (message: string) => void
  disabled?: boolean
}) {
  const [dragging, setDragging] = useState(false)

  function hover(event: DragEvent<HTMLElement>) {
    if (!event.dataTransfer.types.includes('Files')) return
    event.preventDefault()
    event.stopPropagation()
    event.dataTransfer.dropEffect = disabled ? 'none' : 'copy'
    if (!disabled) setDragging(true)
  }

  return {
    dragging: dragging && !disabled,
    dropProps: {
      onDragEnter: hover,
      onDragOver: hover,
      onDragLeave: (event: DragEvent<HTMLElement>) => {
        if (!event.dataTransfer.types.includes('Files')) return
        event.stopPropagation()
        if (!(event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget))) {
          setDragging(false)
        }
      },
      onDrop: (event: DragEvent<HTMLElement>) => {
        const files = event.dataTransfer.files
        if (!event.dataTransfer.types.includes('Files') && files.length === 0) return
        event.preventDefault()
        event.stopPropagation()
        setDragging(false)
        if (disabled) return
        if (files.length !== 1) {
          onError(files.length ? 'Drop one file at a time.' : 'No file was found in that drop.')
          return
        }
        if ([...event.dataTransfer.items].some((item) => item.webkitGetAsEntry?.()?.isDirectory)) {
          onError('Drop a file instead of a folder.')
          return
        }
        onFile(files[0])
      },
    },
  }
}
