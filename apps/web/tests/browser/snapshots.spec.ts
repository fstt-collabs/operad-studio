import { expect, test } from '@playwright/test'
import type { PipelineDetail, RunSnapshot, StartedRun } from '../../src/api/types'
import { addPipeline, api, node, openPipeline, projectWithEnergyFile, waitForRun } from './fixtures'

test('a linked draft uses its upstream columns and can reopen and replay the exact run', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Energy chart', block: 'viz.histogram', config: { column: 'energy', bins: 5 } })
  await openPipeline(page, projectId, pipelineId)
  await node(page, 'output').click()
  const column = page.getByRole('textbox', { name: 'Column', exact: true })
  await expect(column).toHaveValue('energy')
  await page.getByRole('button', { name: 'Suggest columns for Column' }).click()
  await expect(page.getByText('energy.csv', { exact: true })).toBeVisible()
  await page.getByRole('searchbox', { name: 'Filter columns' }).fill('temp')
  await page.getByRole('button', { name: 'temperature', exact: true }).click()
  await expect(column).toHaveValue('temperature')

  const startedResponse = page.waitForResponse((response) => response.url().endsWith('/api/runs') && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Run draft', exact: true }).click()
  const { run_id: runId } = (await (await startedResponse).json()) as StartedRun
  await waitForRun(request, runId)
  const snapshot = await api<RunSnapshot>(request, `/runs/${runId}/snapshot`)
  expect(snapshot.definition.blocks.find((block) => block.id === 'output')?.config.column).toBe('temperature')
  expect(snapshot.inputs[0]).toMatchObject({ kind: 'data_file', id: fileId, block: 'source' })
  const saved = await api<PipelineDetail>(request, `/pipelines/${pipelineId}`)
  expect(saved.definition.blocks.find((block) => block.id === 'output')?.config.column).toBe('energy')

  const reopen = page.getByRole('button', { name: 'Reopen snapshot', exact: true })
  await reopen.click()
  await page.getByRole('alertdialog', { name: 'Unsaved changes' }).getByRole('button', { name: 'Reopen snapshot' }).click()
  await expect(page).toHaveURL(/pipeline=new/)
  await node(page, 'output').click()
  await expect(column).toHaveValue('temperature')
  await column.fill('hours')
  await expect(column).toHaveValue('hours')

  const replayResponse = page.waitForResponse((response) => response.url().endsWith(`/runs/${runId}/rerun`))
  await page.getByRole('button', { name: 'Rerun snapshot', exact: true }).click()
  const { run_id: replay } = (await (await replayResponse).json()) as StartedRun
  await waitForRun(request, replay)
  expect(await api<RunSnapshot>(request, `/runs/${replay}/snapshot`)).toEqual(snapshot)

  const deletion = await request.delete(`/api/data-files/${fileId}`)
  expect(deletion.status()).toBe(204)
  await page.getByRole('button', { name: 'Rerun snapshot', exact: true }).click()
  const diagnostics = page.getByRole('dialog', { name: 'Could not rerun snapshot' })
  await expect(diagnostics.getByText(/data file .* is missing/i)).toBeVisible()
})

test('a block without a known upstream schema still accepts manual columns', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Unwired chart', block: 'viz.histogram', config: { column: 'energy' }, linked: false })
  await openPipeline(page, projectId, pipelineId)
  await node(page, 'output').click()
  await expect(page.getByRole('button', { name: 'Suggest columns for Column' })).toHaveCount(0)
  const column = page.getByRole('textbox', { name: 'Column', exact: true })
  await column.fill('custom')
  await expect(column).toHaveValue('custom')
})
