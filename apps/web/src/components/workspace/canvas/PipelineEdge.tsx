import { BaseEdge, getBezierPath, getSmoothStepPath, type EdgeProps, type SmoothStepEdgeProps } from '@xyflow/react'
import { useLayoutEffect, useRef } from 'react'

export function CurvedPipelineEdge(props: EdgeProps) {
  const [path] = getBezierPath(props)
  return <PipelineEdge {...props} path={path} />
}

export function OrthogonalPipelineEdge(props: EdgeProps & Pick<SmoothStepEdgeProps, 'pathOptions'>) {
  const [path] = getSmoothStepPath({ ...props, ...props.pathOptions })
  return <PipelineEdge {...props} path={path} />
}

function PipelineEdge({ path, data, style, interactionWidth, markerStart, markerEnd }: EdgeProps & { path: string }) {
  const edgeGroup = useRef<SVGGElement>(null)
  const repeatable = typeof data?.slot === 'string'

  useLayoutEffect(() => {
    const group = edgeGroup.current
    const element = group?.querySelector('path')
    if (!group || !element || !repeatable) return
    // Measure from the target so dashes on the shared end of a fan-in match.
    group.style.setProperty('--pipeline-dash-end', `${element.getTotalLength()}px`)
    return () => { group.style.removeProperty('--pipeline-dash-end') }
  }, [path, repeatable])

  return (
    <g ref={edgeGroup}>
      <BaseEdge path={path} style={style} interactionWidth={interactionWidth} markerStart={markerStart} markerEnd={markerEnd} />
    </g>
  )
}
