import type { ValidationIssue } from '@/api/types'
import { Button } from '@/components/ui/button'
import { DialogClose, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { IssueList } from '@/components/workspace/IssueList'

export function WarningDialog({ issues, onConfirm, onClose }: { issues: ValidationIssue[]; onConfirm: () => void; onClose: () => void }) {
  return (
    <>
      <DialogHeader>
        <DialogTitle>Run with warnings?</DialogTitle>
        <DialogDescription>The pipeline will be saved before it runs. These inputs are not connected yet.</DialogDescription>
      </DialogHeader>
      <IssueList issues={issues} />
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Go back</DialogClose>
        <Button onClick={() => { onConfirm(); onClose() }}>Run anyway</Button>
      </DialogFooter>
    </>
  )
}
