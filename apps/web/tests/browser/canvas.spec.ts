import { expect, test } from '@playwright/test'
import { addPipeline, node, openPipeline, projectWithEnergyFile } from './fixtures'

test('deleting a block from its context menu restores its connection with one undo', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const pipelineId = await addPipeline(request, projectId, fileId, { name: 'Energy overview' })
  await openPipeline(page, projectId, pipelineId)
  const source = node(page, 'source')
  const edges = page.locator('.react-flow__edge')
  await expect(edges).toHaveCount(1)
  await source.click({ button: 'right' })
  await page.getByRole('menuitem', { name: 'Delete block' }).click()
  await expect(source).toHaveCount(0)
  await expect(edges).toHaveCount(0)

  await page.keyboard.press('Control+z')
  await expect(source).toBeVisible()
  await expect(edges).toHaveCount(1)
  await page.getByRole('button', { name: 'Redo canvas edit' }).click()
  await expect(source).toHaveCount(0)
  await expect(edges).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo canvas edit' }).click()
  await expect(source).toBeVisible()
  await expect(edges).toHaveCount(1)
})
