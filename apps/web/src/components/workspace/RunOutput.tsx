import type { RunDetail } from '../../api/types'
import { describeEvent } from '../../lib/run'

export function RunLog({ run }: { run: RunDetail | null }) {
  if (!run) return <p className="ws-empty">No run selected. Start a run to see its events here.</p>
  if (run.events.length === 0) return <p className="ws-empty">Waiting for events…</p>
  return (
    <ol className="ws-log">
      {run.events.map((event, index) => (
        <li key={index}>
          <time>{new Date(event.at).toLocaleTimeString()}</time>
          <span className={`ws-log-kind ws-log-${event.kind}`}>{event.kind.replace('_', ' ')}</span>
          <span className="ws-log-message">{describeEvent(event)}</span>
        </li>
      ))}
    </ol>
  )
}

export function RunTimeline({ run }: { run: RunDetail | null }) {
  if (!run) return <p className="ws-empty">No run selected.</p>
  if (run.blocks.length === 0) return <p className="ws-empty">No block results yet.</p>
  return (
    <table className="ws-table">
      <thead>
        <tr><th>Block</th><th>Status</th><th>Duration</th><th>Result</th></tr>
      </thead>
      <tbody>
        {run.blocks.map((block) => {
          const duration = block.started_at && block.finished_at
            ? `${((new Date(block.finished_at).getTime() - new Date(block.started_at).getTime()) / 1000).toFixed(1)}s`
            : '—'
          return (
            <tr key={block.block}>
              <td>{block.block}</td>
              <td><span className={`ws-run-status ws-run-${block.status}`}>{block.status}</span></td>
              <td>{duration}</td>
              <td className="ws-output-cell">{(block.error ?? Object.keys(block.outputs).join(', ')) || '—'}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
