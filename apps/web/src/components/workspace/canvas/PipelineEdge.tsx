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

function PipelineEdge({ path, style, interactionWidth, markerStart, markerEnd }: EdgeProps & { path: string }) {
  const edgeGroup = useRef<SVGGElement>(null)

  useLayoutEffect(() => {
    const group = edgeGroup.current
    const element = group?.querySelector<SVGPathElement>('.react-flow__edge-path')
    if (!group || !element) return
    // Anchor every edge's dash phase at its target, not just repeatable fan-in
    // edges, so all connections share a phase at equal distances from their ends.
    group.style.setProperty('--pipeline-dash-end', `${element.getTotalLength()}px`)
    return () => { group.style.removeProperty('--pipeline-dash-end') }
  }, [path])

  return (
    <g ref={edgeGroup}>
      <BaseEdge path={path} style={style} interactionWidth={interactionWidth} markerStart={markerStart} markerEnd={markerEnd} />
    </g>
  )
}
