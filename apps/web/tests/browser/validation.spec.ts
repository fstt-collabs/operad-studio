import { expect, test } from '@playwright/test'
import type { PipelineDetail, StartedRun } from '../../src/api/types'
import { addPipeline, api, node, openPipeline, projectWithEnergyFile, waitForRun } from './fixtures'

test('a missing connection warns before a draft run and links back to the block', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request, 'Pipeline errors')
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Missing connection', linked: false })
  await openPipeline(page, projectId, pipelineId)
  let runRequests = 0
  page.on('request', (sent) => {
    if (sent.method() === 'POST' && new URL(sent.url()).pathname === '/api/runs') runRequests++
  })
  await page.keyboard.press('Control+Enter')
  const warning = page.getByRole('dialog', { name: 'Run with warnings?' })
  await expect(warning.getByText(/required input/i)).toBeVisible()
  await warning.getByRole('button', { name: 'Go back' }).click()
  await page.getByRole('tab', { name: /^Issues/ }).click()
  await page.getByRole('tabpanel', { name: /^Issues/ }).getByRole('button', { name: /required input/i }).click()
  await expect(page.getByText('Block inspector', { exact: true })).toBeVisible()
  await expect(node(page, 'output')).toHaveClass(/selected/)
  expect(runRequests).toBe(0)
})

test('a config issue focuses the affected field in the inspector', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request, 'Pipeline errors')
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Invalid training target', config: {} })
  const headers = Promise.withResolvers<void>()
  await page.route(/\/api\/data-files\/[^/]+\/columns\?/, async (route) => {
    await headers.promise
    await route.continue()
  })
  await openPipeline(page, projectId, pipelineId)
  await page.keyboard.press('Control+Enter')
  const validation = page.getByRole('dialog', { name: 'Fix validation errors' })
  const target = page.getByRole('textbox', { name: 'Target', exact: true })
  try {
    await validation.getByRole('button', { name: /target/i }).click()
    await expect(target).toBeFocused()
  } finally {
    headers.resolve()
  }
  await expect(page.getByRole('button', { name: 'Suggest columns for Target' })).toBeVisible()
  await expect(target).toBeFocused()
})

test('running a newly invalid draft leaves the saved definition intact', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request, 'Pipeline errors')
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Saved training target' })
  await openPipeline(page, projectId, pipelineId)
  await node(page, 'output').click()
  await page.getByRole('textbox', { name: 'Target', exact: true }).clear()
  const runRequests: string[] = []
  page.on('request', (sent) => {
    if (sent.method() === 'POST' && new URL(sent.url()).pathname === '/api/runs') runRequests.push(sent.url())
  })

  await page.getByRole('button', { name: 'Run draft', exact: true }).click()
  const validation = page.getByRole('dialog', { name: 'Fix validation errors' })
  await expect(validation.getByRole('button', { name: /target/i })).toBeVisible()
  expect(runRequests).toHaveLength(0)
  const saved = await api<PipelineDetail>(request, `/pipelines/${pipelineId}`)
  expect(saved.definition.blocks.find((block) => block.id === 'output')?.config.target).toBe('energy')
})

test('continuing past a missing input warning reports the API rejection in Issues', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request, 'Pipeline errors')
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Unwired training', linked: false })
  await openPipeline(page, projectId, pipelineId)
  await page.keyboard.press('ControlOrMeta+Enter')
  const warning = page.getByRole('dialog', { name: 'Run with warnings?' })
  const response = page.waitForResponse((received) =>
    received.request().method() === 'POST' && new URL(received.url()).pathname === '/api/runs')
  await warning.getByRole('button', { name: 'Run anyway' }).click()
  expect((await response).status()).toBe(422)
  const issues = page.getByRole('tabpanel', { name: /^Issues/ })
  await issues.getByRole('button', { name: /required input/i }).click()
  await expect(node(page, 'output')).toHaveClass(/selected/)
  expect(await api<unknown[]>(request, `/runs?pipeline_id=${pipelineId}`)).toHaveLength(0)
})

test('a failed run links to its block until the current definition changes', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request, 'Pipeline errors')
  const pipelineId = await addPipeline(request, projectId, fileId, {
    name: 'Unknown training target',
    config: { target: 'missing_target' },
  })
  const started = await api<StartedRun>(request, '/runs', { pipeline_id: pipelineId })
  await waitForRun(request, started.run_id, 'failed')
  await openPipeline(page, projectId, pipelineId, started.run_id)
  await page.getByRole('tab', { name: 'Timeline', exact: true }).click()
  const navigation = page.getByRole('button', { name: 'Go to block', exact: true })
  await navigation.click()
  await expect(node(page, 'output')).toHaveClass(/selected/)
  const target = page.getByRole('textbox', { name: 'Target', exact: true })
  await expect(target).toHaveValue('missing_target')
  await target.fill('energy')
  await expect(navigation).toHaveCount(0)
  await expect(page.getByRole('tabpanel', { name: 'Timeline' }).getByText(/missing_target/)).toBeVisible()
})
