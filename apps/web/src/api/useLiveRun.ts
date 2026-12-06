import { useEffect, useState } from 'react'
import { api } from '@/api/client'
import type { RunDetail, RunEvent, RunStatus, StreamedRunEvent } from '@/api/types'
import { isActiveStatus } from '@/lib/run'

export type LiveRun = {
  /** Latest run record, kept in sync with the stream. */
  run: RunDetail | null
  /** `true` while `run` is pending or running. */
  running: boolean
  /** `true` once the stream has delivered anything for this run. */
  live: boolean
  /** `true` when a run id is set but nothing has arrived yet. */
  connecting: boolean
}

type StreamState = {
  runId: string | null
  run: RunDetail | null
  live: boolean
}

const TERMINAL = new Set<RunStatus>(['succeeded', 'failed', 'cancelled', 'skipped'])
const EMPTY: StreamState = { runId: null, run: null, live: false }

/** One `GET /api/runs/{id}/stream` message, tagged with its SSE event name. */
type StreamMessage =
  | { type: 'event'; data: StreamedRunEvent }
  | { type: 'snapshot'; data: RunDetail }

function parse(name: string, raw: string): StreamMessage | null {
  try {
    if (name === 'event') return { type: 'event', data: JSON.parse(raw) as StreamedRunEvent }
    if (name === 'snapshot') return { type: 'snapshot', data: JSON.parse(raw) as RunDetail }
    return null
  } catch {
    return null
  }
}

/**
 * Follow one run in real time over `GET /api/runs/{id}/stream`.
 *
 * The stream replaces polling. The server replays the run's stored events,
 * then pushes each new one as the worker writes it and a snapshot of the block
 * table on every change, closing once the run finishes. Events are buffered
 * locally so a snapshot that arrives mid-stream never drops lines and a run
 * opened after it finished still shows its full history.
 *
 * `EventSource` reconnects by itself after a dropped connection and sends the
 * `Last-Event-ID` header, which the server honours to resume without repeats.
 * We close the source ourselves only when the run reaches a terminal state.
 * State carries the run id it belongs to, so switching runs never shows a
 * stale record: a mismatch renders as "no run" until the new stream arrives.
 */
export function useLiveRun(runId: string | null): LiveRun {
  const [state, setState] = useState<StreamState>(EMPTY)

  useEffect(() => {
    if (!runId) return
    const source = new EventSource(api.runs.streamUrl(runId))
    const events: RunEvent[] = []
    let closed = false

    const close = () => {
      if (closed) return
      closed = true
      source.close()
    }

    const handle = (message: MessageEvent<string>) => {
      if (closed) return
      const parsed = parse(message.type, message.data)
      if (!parsed) return
      if (parsed.type === 'event') {
        const { seq: _seq, ...event } = parsed.data
        events.push(event as RunEvent)
        setState((current) => ({
          runId,
          run: current.run?.id === runId ? { ...current.run, events: [...events] } : null,
          live: true,
        }))
        return
      }
      setState({ runId, run: { ...parsed.data, events: [...events] }, live: true })
      if (TERMINAL.has(parsed.data.status)) close()
    }

    for (const name of ['event', 'snapshot'] as const) {
      source.addEventListener(name, handle as EventListener)
    }
    source.addEventListener('open', () => {
      if (closed) return
      setState((current) => ({ runId, run: current.run?.id === runId ? current.run : null, live: true }))
    })

    return () => {
      closed = true
      source.close()
    }
  }, [runId])

  const current = state.runId === runId ? state : EMPTY
  const running = current.run ? isActiveStatus(current.run.status) : false
  return {
    run: current.run,
    running,
    live: current.live,
    connecting: Boolean(runId) && !current.live,
  }
}
