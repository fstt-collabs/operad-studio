import type { ComponentProps } from "react"
import { cn } from "cn"

/**
 * Native scroll container. The scrollbar reserves its own gutter, so content
 * never sits underneath it and nothing shifts when it appears.
 */
function ScrollArea({
  className,
  viewportClassName,
  children,
  ...props
}: ComponentProps<"div"> & { viewportClassName?: string }) {
  return (
    <div
      data-slot="scroll-area"
      className={cn("overflow-auto [scrollbar-gutter:stable]", className)}
      {...props}
    >
      <div data-slot="scroll-area-viewport" className={cn("min-h-full", viewportClassName)}>
        {children}
      </div>
    </div>
  )
}

export { ScrollArea }
