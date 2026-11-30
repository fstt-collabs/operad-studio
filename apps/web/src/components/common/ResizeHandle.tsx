import type { PointerEvent as ReactPointerEvent } from 'react'
import { cn } from '@/lib/utils'

type PanelControls = {
  begin: (event: ReactPointerEvent<HTMLDivElement>) => void
  move: (event: ReactPointerEvent<HTMLDivElement>) => void
  end: (event: ReactPointerEvent<HTMLDivElement>) => void
  nudge: (delta: number) => void
}

type AxisKey = 'ArrowLeft' | 'ArrowRight' | 'ArrowUp' | 'ArrowDown'

type ResizeHandleProps = {
  panel: PanelControls
  orientation: 'vertical' | 'horizontal'
  label: string
  /** The arrow key that expands the panel (nudges size up). */
  expandKey: AxisKey
  className?: string
}

const STEP = 16

/** Zero-width resize handle with a comfortable hit area, used by every panel edge. */
export function ResizeHandle({ panel, orientation, label, expandKey, className }: ResizeHandleProps) {
  const vertical = orientation === 'vertical'
  const keys: [AxisKey, AxisKey] = vertical ? ['ArrowLeft', 'ArrowRight'] : ['ArrowUp', 'ArrowDown']

  function onKeyDown(event: React.KeyboardEvent<HTMLDivElement>) {
    if (event.key !== keys[0] && event.key !== keys[1]) return
    event.preventDefault()
    panel.nudge(event.key === expandKey ? STEP : -STEP)
  }

  return (
    <div
      role="separator"
      aria-label={label}
      aria-orientation={orientation}
      tabIndex={0}
      className={cn(
        'relative z-[3] flex-none outline-none',
        vertical
          ? 'w-0 cursor-col-resize touch-none after:absolute after:inset-y-0 after:-right-[3px] after:-left-[3px] after:content-[""] before:pointer-events-none before:absolute before:inset-y-0 before:-right-px before:-left-px before:content-[""] hover:before:bg-primary focus-visible:before:bg-primary'
          : 'h-0 w-full cursor-row-resize touch-none after:absolute after:-top-[3px] after:-bottom-[3px] after:inset-x-0 after:content-[""] before:pointer-events-none before:absolute before:-top-px before:-bottom-px before:inset-x-0 before:content-[""] hover:before:bg-primary focus-visible:before:bg-primary',
        className,
      )}
      onPointerDown={panel.begin}
      onPointerMove={panel.move}
      onPointerUp={panel.end}
      onPointerCancel={panel.end}
      onKeyDown={onKeyDown}
    />
  )
}
