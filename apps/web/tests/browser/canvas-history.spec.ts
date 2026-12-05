import { expect, test } from '@playwright/test'
import { addPipeline, canvasHistory, canvasLinks, node, openPipeline, projectWithEnergyFile, storePipeline } from './fixtures'

test('one undo restores all attached connections after context-menu deletion', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await storePipeline(request, projectId, {
    name: 'Two charts from one source',
    blocks: [
      { id: 'source', block: 'data.load_csv', config: { file_id: fileId }, position: { x: 0, y: 90 } },
      { id: 'energy', block: 'viz.histogram', config: { column: 'energy' }, position: { x: 360, y: 0 } },
      { id: 'hours', block: 'viz.histogram', config: { column: 'hours' }, position: { x: 360, y: 190 } },
    ],
    links: ['energy', 'hours'].map((block) => ({
      source: { block: 'source', port: 'data' },
      target: { block, port: 'data' },
    })),
  })
  await openPipeline(page, projectId, pipelineId)
  const source = node(page, 'source')
  const edges = canvasLinks(page)
  await expect(edges).toHaveCount(2)
  const edgeIds = () => edges.evaluateAll((elements) => elements.map((element) => element.getAttribute('data-id')))
  const before = await edgeIds()

  await source.click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Delete block' }).click()
  await expect(edges).toHaveCount(0)
  await expect(node(page, 'energy')).toBeVisible()
  await expect(node(page, 'hours')).toBeVisible()

  const { undo, redo } = canvasHistory(page)
  await undo.click()
  await expect(source).toBeVisible()
  await expect.poll(edgeIds).toEqual(before)
  await expect(undo).toBeDisabled()
  await redo.click()
  await expect(source).toHaveCount(0)
  await expect(edges).toHaveCount(0)
})

test('undo remains available after the last block is deleted', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await storePipeline(request, projectId, {
    name: 'Only a source',
    blocks: [{ id: 'source', block: 'data.load_csv', config: { file_id: fileId } }],
    links: [],
  })
  await openPipeline(page, projectId, pipelineId)
  await node(page, 'source').click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Delete block' }).click()
  await expect(page.getByText('Start with a block', { exact: true })).toBeVisible()
  await canvasHistory(page).undo.click()
  await expect(node(page, 'source')).toBeVisible()
  await expect(page.getByText('Start with a block', { exact: true })).toHaveCount(0)
})

test('redo restores a block added from the library with the same instance id', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Extend an energy pipeline' })
  await openPipeline(page, projectId, pipelineId)
  await page.getByRole('searchbox', { name: 'Search blocks' }).fill('viz.histogram')
  await page.getByRole('button', { name: /Histogram/ }).click()
  const chart = node(page, 'block_3')
  await expect(chart.getByText('Histogram', { exact: true })).toBeVisible()

  const { undo, redo } = canvasHistory(page)
  await undo.click()
  await expect(chart).toHaveCount(0)
  await redo.click()
  await expect(chart.getByText('Histogram', { exact: true })).toBeVisible()
  await expect(canvasLinks(page)).toHaveCount(1)
})

test('redo recreates a duplicated block with its original settings', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Duplicate a training block' })
  await openPipeline(page, projectId, pipelineId)
  await node(page, 'output').click()
  await page.getByRole('button', { name: 'Duplicate', exact: true }).click()

  const copy = node(page, 'block_3')
  const target = page.getByRole('textbox', { name: 'Target', exact: true })
  await expect(copy).toBeVisible()
  await expect(target).toHaveValue('energy')
  await target.fill('hours')
  await node(page, 'output').click()
  await expect(target).toHaveValue('energy')

  const { undo, redo } = canvasHistory(page)
  await undo.click()
  await undo.click()
  await expect(copy).toHaveCount(0)
  await redo.click()
  await copy.click()
  await expect(target).toHaveValue('energy')
})

test('undoing a settings change restores the saved state and redo makes it dirty', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Training target history' })
  await openPipeline(page, projectId, pipelineId)
  const status = page.getByRole('contentinfo')
  await expect(status.getByText('Saved', { exact: true })).toBeVisible()
  await node(page, 'output').click()
  await page.getByRole('textbox', { name: 'Target', exact: true }).fill('hours')
  await expect(status.getByText('Unsaved changes', { exact: true })).toBeVisible()

  const { undo, redo } = canvasHistory(page)
  await undo.click()
  await expect(status.getByText('Saved', { exact: true })).toBeVisible()
  await redo.click()
  await expect(status.getByText('Unsaved changes', { exact: true })).toBeVisible()
  await node(page, 'output').click()
  await expect(page.getByRole('textbox', { name: 'Target', exact: true })).toHaveValue('hours')
})

test('undo restores positions before auto-layout and redo reapplies the layout', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Layout history' })
  await openPipeline(page, projectId, pipelineId)
  const positions = () => page.locator('.react-flow__node').evaluateAll(
    (nodes) => nodes.map((item) => (item as HTMLElement).style.transform),
  )
  await expect(canvasLinks(page)).toHaveCount(1)
  const saved = await positions()
  await page.getByRole('button', { name: 'Auto-layout' }).click()
  await expect.poll(positions).not.toEqual(saved)
  const arranged = await positions()

  const { undo, redo } = canvasHistory(page)
  await undo.click()
  await expect.poll(positions).toEqual(saved)
  await expect(undo).toBeDisabled()
  await redo.click()
  await expect.poll(positions).toEqual(arranged)
  await expect(canvasLinks(page)).toHaveCount(1)
})

test('changing edge style preserves the redo path', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Edge display style' })
  await openPipeline(page, projectId, pipelineId)
  await node(page, 'output').click()
  await page.getByRole('button', { name: 'Duplicate', exact: true }).click()

  const { undo, redo } = canvasHistory(page)
  await undo.click()
  await page.getByRole('button', { name: 'Use curved connections' }).click()
  await expect(page.getByRole('button', { name: 'Use right-angle connections' })).toBeVisible()
  await expect(undo).toBeDisabled()
  await redo.click()
  await expect(node(page, 'block_3')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Use right-angle connections' })).toBeVisible()
})
