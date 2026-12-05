import { expect, test } from '@playwright/test'
import { addPipeline, canvasHistory, canvasLinks, node, openPipeline, projectWithEnergyFile } from './fixtures'

test('a connection drawn between handles can be undone and redone', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Wire the training block', linked: false })
  await openPipeline(page, projectId, pipelineId)
  const source = node(page, 'source').locator('[data-handleid="out:data"]')
  const target = node(page, 'output').locator('[data-handleid="in:data"]')
  await source.dragTo(target)
  const edges = canvasLinks(page)
  await expect(edges).toHaveCount(1)
  const { undo, redo } = canvasHistory(page)
  await undo.click()
  await expect(edges).toHaveCount(0)
  await redo.click()
  await expect(edges).toHaveCount(1)
  await expect(edges).toHaveAttribute('data-id', /source.*output/)
})
