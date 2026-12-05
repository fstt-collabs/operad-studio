import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { addPipeline, canvasHistory, canvasLinks, node, openPipeline, projectWithEnergyFile, storePipeline } from './fixtures'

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

async function openComparison(page: Page, request: APIRequestContext) {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const models = ['alpha', 'beta']
  const pipelineId = await storePipeline(request, projectId, {
    name: 'Compare two train blocks',
    blocks: [
      { id: 'source', block: 'data.load_csv', config: { file_id: fileId }, position: { x: 0, y: 90 } },
      ...models.map((id, index) => ({
        id, block: 'model.train', config: { target: 'energy' }, position: { x: 310, y: index * 220 },
      })),
      { id: 'comparison', block: 'eval.compare_models', config: { target: 'energy' }, position: { x: 650, y: 90 } },
    ],
    links: [
      ...[...models, 'comparison'].map((block) => ({
        source: { block: 'source', port: 'data' },
        target: { block, port: 'data' },
      })),
      ...models.map((block) => ({
        source: { block, port: 'model' },
        target: { block: 'comparison', port: 'models', slot: `${block}-slot` },
      })),
    ],
  })
  await openPipeline(page, projectId, pipelineId)
  return node(page, 'comparison').getByRole('button', { name: /^models:/ })
}

test('moving a repeatable input preserves its slot ids and its undo order', async ({ page, request }) => {
  const group = await openComparison(page, request)
  const labels = page.getByLabel('Connection order').locator('li [title]')
  await group.click()
  await expect(labels).toHaveText(['alpha.model', 'beta.model'])
  await page.getByRole('button', { name: 'Move slot 2 up' }).click()
  await expect(labels).toHaveText(['beta.model', 'alpha.model'])

  const { undo, redo } = canvasHistory(page)
  await page.keyboard.press('Escape')
  await undo.click()
  await group.click()
  await expect(labels).toHaveText(['alpha.model', 'beta.model'])
  await page.keyboard.press('Escape')
  await redo.click()
  await group.click()
  await expect(labels).toHaveText(['beta.model', 'alpha.model'])
  await expect(page.locator('.react-flow__edge[data-id="slot:comparison:models:beta-slot"]')).toHaveCount(1)
})

test('removing one repeatable slot can be undone independently', async ({ page, request }) => {
  const group = await openComparison(page, request)
  const labels = page.getByLabel('Connection order').locator('li [title]')
  await group.click()
  await page.getByRole('button', { name: 'Remove slot 1' }).click()
  await expect(labels).toHaveText(['beta.model'])
  await expect(group).toHaveAccessibleName('models: 1 connection')

  await page.keyboard.press('Escape')
  await canvasHistory(page).undo.click()
  await group.click()
  await expect(labels).toHaveText(['alpha.model', 'beta.model'])
  await expect(group).toHaveAccessibleName('models: 2 connections')
})
