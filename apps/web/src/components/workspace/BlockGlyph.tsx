import { BrainCircuit, ChartNoAxesColumn, Cpu, Database, FileDown, Layers, Package, WandSparkles } from 'lucide-react'

export function BlockGlyph({ blockId, size = 15 }: { blockId: string; size?: number }) {
  if (blockId.startsWith('data.') || blockId.startsWith('source')) return <Database aria-hidden size={size} />
  if (blockId.startsWith('features.') || blockId.startsWith('transform')) return <WandSparkles aria-hidden size={size} />
  if (blockId.startsWith('model.')) return <BrainCircuit aria-hidden size={size} />
  if (blockId.startsWith('eval.') || blockId.startsWith('viz.')) return <ChartNoAxesColumn aria-hidden size={size} />
  if (blockId.startsWith('deep_learning.')) return <Cpu aria-hidden size={size} />
  if (blockId.startsWith('artifact.') || blockId.includes('load')) return <Package aria-hidden size={size} />
  if (blockId.startsWith('export.') || blockId.startsWith('sink.')) return <FileDown aria-hidden size={size} />
  return <Layers aria-hidden size={size} />
}
