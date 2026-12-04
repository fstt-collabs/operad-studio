import { ScrollArea as ScrollAreaPrimitive } from "@base-ui/react/scroll-area"
import { cn } from "cn"

type ScrollAreaProps = ScrollAreaPrimitive.Root.Props & {
  viewportClassName?: string
  onScroll?: ScrollAreaPrimitive.Viewport.Props["onScroll"]
}

function ScrollArea({
  className,
  viewportClassName,
  children,
  onScroll,
  ...props
}: ScrollAreaProps) {
  return (
    <ScrollAreaPrimitive.Root
      data-slot="scroll-area"
      className={cn("relative isolate flex min-w-0 flex-col overflow-clip", className)}
      {...props}
    >
      <ScrollAreaPrimitive.Viewport
        data-slot="scroll-area-viewport"
        className="min-h-0 flex-auto rounded-[inherit] focus-visible:outline-offset-[-2px]"
        onScroll={onScroll}
      >
        <ScrollAreaPrimitive.Content className={viewportClassName}>
          {children}
        </ScrollAreaPrimitive.Content>
      </ScrollAreaPrimitive.Viewport>
      <ScrollBar orientation="vertical" />
      <ScrollBar orientation="horizontal" />
      <ScrollAreaPrimitive.Corner />
    </ScrollAreaPrimitive.Root>
  )
}

function ScrollBar({ orientation }: { orientation: "vertical" | "horizontal" }) {
  return (
    <ScrollAreaPrimitive.Scrollbar
      data-slot="scroll-area-scrollbar"
      orientation={orientation}
      className={cn(
        "z-10 flex opacity-0 transition-opacity delay-500 duration-200 motion-reduce:transition-none",
        "hover:opacity-100 hover:delay-0 data-[scrolling]:opacity-100 data-[scrolling]:delay-0",
        "data-[orientation=horizontal]:h-[10px] data-[orientation=horizontal]:flex-col",
        "data-[orientation=horizontal]:px-1.5 data-[orientation=horizontal]:pt-[3px]",
        "data-[orientation=vertical]:w-[10px] data-[orientation=vertical]:px-[3px] data-[orientation=vertical]:py-1.5",
      )}
    >
      <ScrollAreaPrimitive.Thumb
        data-slot="scroll-area-thumb"
        className={cn(
          "rounded-full bg-muted-foreground/70 hover:bg-muted-foreground active:bg-muted-foreground forced-colors:bg-[CanvasText]",
          orientation === "vertical" ? "w-[3px]" : "h-[3px]",
        )}
      />
    </ScrollAreaPrimitive.Scrollbar>
  )
}

export { ScrollArea }
