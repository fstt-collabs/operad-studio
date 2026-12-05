import type { ValidationIssue } from '@/api/types'
import { Button } from '@/components/ui/button'
import { DialogClose, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { ScrollArea } from '@/components/ui/scroll-area'
import { IssueList } from '@/components/workspace/IssueList'

export function ValidationDialog({ issues, onFocusIssue, onClose }: {
  issues: ValidationIssue[]
  onFocusIssue?: (issue: ValidationIssue) => void
  onClose: () => void
}) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>{onFocusIssue ? 'Fix validation errors' : 'Could not rerun snapshot'}</DialogTitle>
        <DialogDescription>
          {onFocusIssue ? 'Select an issue to locate the affected block, field, or port.' : 'Check the recorded dependencies below.'}
        </DialogDescription>
      </DialogHeader>
      <ScrollArea className="max-h-[55vh]">
        <div className="flex flex-col gap-1">
          <IssueList issues={issues} onSelect={onFocusIssue && ((issue) => { onFocusIssue(issue); onClose() })} />
        </div>
      </ScrollArea>
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
      </DialogFooter>
    </>
  )
}
