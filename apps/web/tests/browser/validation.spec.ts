import { expect, test } from '@playwright/test'
import { addPipeline, node, openPipeline, projectWithEnergyFile } from './fixtures'

test('a missing connection blocks a draft run and links back to the block', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request, 'Pipeline errors')
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Missing connection', linked: false })
  await openPipeline(page, projectId, pipelineId)
  let runRequests = 0
  page.on('request', (sent) => {
    if (sent.method() === 'POST' && new URL(sent.url()).pathname === '/api/runs') runRequests++
  })
  await page.keyboard.press('Control+Enter')
  const validation = page.getByRole('dialog', { name: 'Fix validation errors' })
  await expect(validation).toBeVisible()
  await validation.getByRole('button', { name: /required input/i }).click()
  await expect(page.getByText('Block inspector', { exact: true })).toBeVisible()
  await expect(node(page, 'output')).toHaveClass(/selected/)
  expect(runRequests).toBe(0)
})

test('a config issue focuses the affected field in the inspector', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request, 'Pipeline errors')
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Invalid training target', config: {} })
  await openPipeline(page, projectId, pipelineId)
  await page.keyboard.press('Control+Enter')
  const validation = page.getByRole('dialog', { name: 'Fix validation errors' })
  await validation.getByRole('button', { name: /target/i }).click()
  await expect(page.getByLabel('Target', { exact: true })).toBeFocused()
})
