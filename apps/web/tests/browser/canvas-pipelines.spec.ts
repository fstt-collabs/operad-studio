import { expect, test } from '@playwright/test'
import type { PipelineDetail } from '../../src/api/types'
import { addPipeline, canvasHistory, node, openPipeline, projectWithEnergyFile } from './fixtures'

test('cancelling a pipeline switch keeps undo history and confirming starts fresh', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const original = await addPipeline(request, projectId, fileId, { name: 'Original training' })
  const alternate = await addPipeline(request, projectId, fileId, { name: 'Alternate training', config: { target: 'hours' } })
  await openPipeline(page, projectId, original)
  await node(page, 'output').click()
  const target = page.getByRole('textbox', { name: 'Target', exact: true })
  await target.fill('temperature')

  const otherPipeline = page.getByRole('button', { name: /^Alternate training/ })
  const dialog = page.getByRole('alertdialog', { name: 'Unsaved changes' })
  await otherPipeline.click()
  await dialog.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`pipeline=${original}`))
  await expect(target).toHaveValue('temperature')
  await expect(canvasHistory(page).undo).toBeEnabled()

  await otherPipeline.click()
  await dialog.getByRole('button', { name: 'Discard changes' }).click()
  await expect(page).toHaveURL(new RegExp(`pipeline=${alternate}`))
  await node(page, 'output').click()
  await expect(target).toHaveValue('hours')
  const { undo, redo } = canvasHistory(page)
  await expect(undo).toBeDisabled()
  await expect(redo).toBeDisabled()
})

test('duplicating a pipeline saves its current definition with a fresh undo history', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const original = await addPipeline(request, projectId, fileId, { name: 'Energy training' })
  await openPipeline(page, projectId, original)
  await node(page, 'output').click()
  const target = page.getByRole('textbox', { name: 'Target', exact: true })
  await target.fill('hours')
  const { undo, redo } = canvasHistory(page)
  await expect(undo).toBeEnabled()
  await page.getByRole('button', { name: 'More pipeline actions' }).click()
  await page.getByRole('menuitem', { name: 'Duplicate pipeline' }).click()
  await expect(page.getByRole('textbox', { name: 'Pipeline name' })).toHaveValue('Energy training copy')
  await expect(page).not.toHaveURL(new RegExp(`pipeline=${original}`))
  await expect(page.getByRole('contentinfo').getByText('Saved', { exact: true })).toBeVisible()
  await expect(undo).toBeDisabled()
  await expect(redo).toBeDisabled()
  await node(page, 'output').click()
  await expect(target).toHaveValue('hours')
})

test('editing while a duplicate is being saved keeps the current canvas open', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const original = await addPipeline(request, projectId, fileId, { name: 'Delayed duplicate' })
  await openPipeline(page, projectId, original)
  await node(page, 'output').click()
  const target = page.getByRole('textbox', { name: 'Target', exact: true })
  const release = Promise.withResolvers<void>()
  const createPath = `/api/projects/${projectId}/pipelines`
  await page.route(`**${createPath}`, async (route) => {
    if (route.request().method() === 'POST') await release.promise
    await route.continue()
  })
  const isCopy = (url: string, method: string) => method === 'POST' && new URL(url).pathname === createPath
  const pending = page.waitForRequest((sent) => isCopy(sent.url(), sent.method()))
  const response = page.waitForResponse((received) => isCopy(received.url(), received.request().method()))
  await page.getByRole('button', { name: 'More pipeline actions' }).click()
  await page.getByRole('menuitem', { name: 'Duplicate pipeline' }).click()
  try {
    await pending
    await target.fill('temperature')
    await expect(target).toHaveValue('temperature')
  } finally {
    release.resolve()
  }

  const copy = await (await response).json() as PipelineDetail
  expect(copy.definition.blocks.find((block) => block.id === 'output')?.config.target).toBe('energy')
  await expect(page.getByText('Pipeline duplicated.', { exact: true })).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`pipeline=${original}`))
  await expect(target).toHaveValue('temperature')
  await expect(canvasHistory(page).undo).toBeEnabled()
})
