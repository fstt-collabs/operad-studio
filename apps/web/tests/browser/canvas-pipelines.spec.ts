import { expect, test } from '@playwright/test'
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
