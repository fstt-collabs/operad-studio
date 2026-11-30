import { BrainCircuit, ChartNoAxesColumn, Cpu, Database, FileDown, Layers, Package, WandSparkles } from 'lucide-react'

export function BlockGlyph({ blockId, size = 15, className }: { blockId: string; size?: number; className?: string }) {
  const props = { 'aria-hidden': true, size, className } as const
  if (blockId.startsWith('data.') || blockId.startsWith('source')) return <Database {...props} />
  if (blockId.startsWith('features.') || blockId.startsWith('transform')) return <WandSparkles {...props} />
  if (blockId.startsWith('model.')) return <BrainCircuit {...props} />
  if (blockId.startsWith('eval.') || blockId.startsWith('viz.')) return <ChartNoAxesColumn {...props} />
  if (blockId.startsWith('deep_learning.')) return <Cpu {...props} />
  if (blockId.startsWith('artifact.') || blockId.includes('load')) return <Package {...props} />
  if (blockId.startsWith('export.') || blockId.startsWith('sink.')) return <FileDown {...props} />
  return <Layers {...props} />
}
