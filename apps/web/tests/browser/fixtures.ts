import { randomUUID } from 'node:crypto'
import { expect, type APIRequestContext, type Page } from '@playwright/test'
import type { PipelineDefinition, RunDetail, StartedRun } from '../../src/api/types'

export const csv = 'temperature,hours,energy\n18,4,22\n21,5,28\n24,3,24\n26,6,38\n29,7,45\n32,8,54\n'

export async function api<T>(request: APIRequestContext, path: string, data?: object): Promise<T> {
  const response = await (data ? request.post(`/api${path}`, { data }) : request.get(`/api${path}`))
  expect(response.ok(), `${path} returned ${response.status()}: ${await response.text()}`).toBe(true)
  return response.json() as Promise<T>
}

export async function projectWithEnergyFile(request: APIRequestContext, scenario = 'Energy analysis') {
  const project = await api<{ id: string }>(request, '/projects', { name: `${scenario} ${randomUUID()}` })
  const file = await api<{ id: string }>(request, `/projects/${project.id}/data-files`, {
    name: 'energy.csv',
    content: Buffer.from(csv).toString('base64'),
  })
  return { projectId: project.id, fileId: file.id }
}

export async function storePipeline(
  request: APIRequestContext,
  projectId: string,
  definition: PipelineDefinition,
) {
  const pipeline = await api<{ id: string }>(request, `/projects/${projectId}/pipelines`, {
    name: definition.name,
    definition,
  })
  return pipeline.id
}

export async function addPipeline(
  request: APIRequestContext,
  projectId: string,
  fileId: string,
  options: { name: string; block?: string; config?: Record<string, unknown>; linked?: boolean },
) {
  const { name, block = 'model.train', config = { target: 'energy' }, linked = true } = options
  const definition: PipelineDefinition = {
    name,
    blocks: [
      { id: 'source', block: 'data.load_csv', config: { file_id: fileId }, position: { x: 0, y: 100 } },
      { id: 'output', block, config, position: { x: 350, y: 100 } },
    ],
    links: linked ? [{ source: { block: 'source', port: 'data' }, target: { block: 'output', port: 'data' } }] : [],
  }
  return storePipeline(request, projectId, definition)
}

export function node(page: Page, id: string) {
  return page.locator(`.react-flow__node[data-id="${id}"]`)
}

export function canvasHistory(page: Page) {
  return {
    undo: page.getByRole('button', { name: 'Undo canvas edit' }),
    redo: page.getByRole('button', { name: 'Redo canvas edit' }),
  }
}

export function canvasLinks(page: Page) {
  return page.locator('.react-flow__edge')
}

export async function openPipeline(page: Page, projectId: string, pipelineId: string, runId?: string) {
  await page.goto(`/#/projects/${projectId}?pipeline=${pipelineId}${runId ? `&run=${runId}` : ''}`)
  await expect(node(page, 'source')).toBeVisible()
}

export async function waitForRun(request: APIRequestContext, runId: string, status = 'succeeded') {
  let run: RunDetail | undefined
  await expect.poll(async () => {
    run = await api<RunDetail>(request, `/runs/${runId}`)
    return ['succeeded', 'failed', 'cancelled', 'skipped'].includes(run.status)
  }, { timeout: 90_000, message: `Run ${runId} reached a terminal state` }).toBe(true)
  expect(run?.status, run?.issue?.message ?? run?.blocks.find((block) => block.error)?.error ?? '').toBe(status)
}

export async function startSavedRun(request: APIRequestContext, pipelineId: string) {
  const run = await api<StartedRun>(request, '/runs', { pipeline_id: pipelineId })
  await waitForRun(request, run.run_id)
  return run.run_id
}
