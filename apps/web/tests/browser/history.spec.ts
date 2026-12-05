import { expect, test } from '@playwright/test'
import { addPipeline, openPipeline, projectWithEnergyFile, startSavedRun } from './fixtures'

test('runs and artifacts follow the open pipeline and each group opens its run', async ({ page, request }) => {
  const { projectId, fileId } = await projectWithEnergyFile(request)
  const energy = await addPipeline(request, projectId, fileId, {
    name: 'Energy distribution',
    block: 'viz.histogram',
    config: { column: 'energy', bins: 5 },
  })
  const forecast = await addPipeline(request, projectId, fileId, { name: 'Energy forecast' })
  const first = await startSavedRun(request, energy)
  const second = await startSavedRun(request, energy)
  const forecastRun = await startSavedRun(request, forecast)
  await openPipeline(page, projectId, energy)

  const resources = page.getByRole('complementary', { name: 'Project resources' })
  await resources.getByRole('tab', { name: /^Runs/ }).click()
  await expect(resources.getByRole('button', { name: /^Run [12] / })).toHaveCount(2)

  await resources.getByRole('tab', { name: /^Artifacts/ }).click()
  await resources.getByRole('button', { name: 'Open Run 1 logs' }).click()
  await expect(page).toHaveURL(new RegExp(`run=${first}`))
  await expect(page.getByRole('tab', { name: 'Logs', exact: true })).toHaveAttribute('aria-selected', 'true')
  await resources.getByRole('button', { name: 'Open Run 2 logs' }).click()
  await expect(page).toHaveURL(new RegExp(`run=${second}`))
  await expect(page.getByRole('tab', { name: 'Logs', exact: true })).toHaveAttribute('aria-selected', 'true')

  await resources.getByRole('tab', { name: /^Pipelines/ }).click()
  await resources.getByRole('button', { name: /^Energy forecast/ }).click()
  await expect(page).toHaveURL(new RegExp(`pipeline=${forecast}`))
  await resources.getByRole('tab', { name: /^Runs/ }).click()
  await expect(resources.getByRole('button', { name: /^Run [12] / })).toHaveCount(1)
  await resources.getByRole('tab', { name: /^Artifacts/ }).click()
  await expect(resources.getByRole('button', { name: /^Open Run [12] logs$/ })).toHaveCount(1)
  await resources.getByRole('button', { name: 'Open Run 1 logs' }).click()
  await expect(page).toHaveURL(new RegExp(`pipeline=${forecast}.*run=${forecastRun}`))
  await expect(page.getByRole('tab', { name: 'Logs', exact: true })).toHaveAttribute('aria-selected', 'true')
})
