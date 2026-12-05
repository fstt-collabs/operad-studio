import { expect, test } from '@playwright/test'
import { addPipeline, node, openPipeline, projectWithEnergyFile } from './fixtures'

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
