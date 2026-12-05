import { useState } from 'react'
import type { ValidationIssue } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { ScrollArea } from '@/components/ui/scroll-area'
import { IssueList } from '@/components/workspace/IssueList'

export function ValidationDialog({ issues, onFocusIssue, onClose }: {
  issues: ValidationIssue[]
  onFocusIssue: (issue: ValidationIssue) => void
  onClose: () => void
}) {
  const [destination, setDestination] = useState<ValidationIssue | null>(null)
  return (
    <Dialog
      open={destination === null}
      onOpenChange={(open) => { if (!open && destination === null) onClose() }}
      onOpenChangeComplete={(open) => {
        if (open || destination === null) return
        onClose()
        onFocusIssue(destination)
      }}
    >
      <DialogContent finalFocus={destination === null}>
        <DialogHeader>
          <DialogTitle>Fix validation errors</DialogTitle>
          <DialogDescription>Select an issue to locate the affected block, field, or port.</DialogDescription>
        </DialogHeader>
        <ScrollArea className="max-h-[55vh]">
          <div className="flex flex-col gap-1">
            <IssueList issues={issues} onSelect={setDestination} />
          </div>
        </ScrollArea>
        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
