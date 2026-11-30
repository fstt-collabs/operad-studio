import type { ValidationIssue } from '@/api/types'
import { Button } from '@/components/ui/button'
import { DialogClose, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { IssueList } from '@/components/workspace/IssueList'

export function ValidationDialog({ issues, onFocusIssue, onClose }: { issues: ValidationIssue[]; onFocusIssue: (issue: ValidationIssue) => void; onClose: () => void }) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>Fix validation errors</DialogTitle>
        <DialogDescription>Pick an issue to select the block and port it concerns. Saving is blocked until these are resolved.</DialogDescription>
      </DialogHeader>
      <div className="flex max-h-[55vh] flex-col gap-1 overflow-y-auto">
        <IssueList issues={issues} onSelect={(issue) => { onFocusIssue(issue); onClose() }} />
      </div>
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
      </DialogFooter>
    </>
  )
}
