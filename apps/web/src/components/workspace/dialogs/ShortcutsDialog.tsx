import type { ReactNode } from 'react'
import { ArrowDown, ArrowUp } from 'lucide-react'
import { Kbd } from '@/components/common/Kbd'
import { Button } from '@/components/ui/button'
import { DialogClose, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'

export function ShortcutsDialog() {
  const shortcuts: Array<{ keys: ReactNode; label: string }> = [
    { keys: 'Ctrl/Cmd + K', label: 'Command palette' },
    { keys: 'Ctrl/Cmd + S', label: 'Save pipeline' },
    { keys: 'Ctrl/Cmd + Enter', label: 'Run without saving' },
    { keys: 'Ctrl/Cmd + B', label: 'Toggle resources' },
    { keys: 'Ctrl/Cmd + I', label: 'Toggle pipeline builder' },
    { keys: 'Ctrl/Cmd + J', label: 'Toggle output' },
    { keys: 'Ctrl/Cmd + Shift + M', label: 'Show issues' },
    { keys: <><ArrowUp aria-hidden size={11} className="icon-align" /><ArrowDown aria-hidden size={11} className="icon-align" /> / Enter</>, label: 'Navigate the command palette' },
    { keys: 'Ctrl/Cmd + Z', label: 'Undo canvas edit' },
    { keys: 'Ctrl/Cmd + Shift + Z or Ctrl + Y', label: 'Redo canvas edit' },
    { keys: 'Shift + drag empty canvas', label: 'Select blocks in a rectangle' },
    { keys: 'Shift + click', label: 'Add or remove an item from selection' },
    { keys: 'Drag empty canvas', label: 'Pan the canvas' },
    { keys: 'Drag a selected block', label: 'Move selected blocks together' },
    { keys: 'Ctrl/Cmd + C, V', label: 'Copy and paste selected blocks' },
    { keys: 'Ctrl/Cmd + D', label: 'Duplicate selected blocks' },
    { keys: 'Delete / Backspace', label: 'Remove selection' },
    { keys: 'Escape', label: 'Clear selection or close dialog' },
    { keys: '?', label: 'This reference' },
  ]
  return (
    <>
      <DialogHeader>
        <DialogTitle>Keyboard shortcuts</DialogTitle>
        <DialogDescription>Shortcuts are ignored while typing in a field.</DialogDescription>
      </DialogHeader>
      <ul className="flex list-none flex-col gap-1.5 text-sm">
        {shortcuts.map(({ keys, label }) => (
          <li key={label} className="flex items-center justify-between gap-4">
            <Kbd>{keys}</Kbd>
            <span>{label}</span>
          </li>
        ))}
      </ul>
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
      </DialogFooter>
    </>
  )
}
