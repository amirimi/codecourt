import {expect, test, type Page} from '@playwright/test'

const WORKBENCH = '/investigate/inference-request-cancellation'
const SHOTS = process.env.LICODE_SHOTS
const TYPO = `async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(tsk)
    except asyncio.CancelledError:
        audit.append("request cancelled")
        raise
`

async function shot(page: Page, name: string, fullPage = false) {
  if (SHOTS) await page.screenshot({path: `${SHOTS}/${name}.png`, fullPage})
}

async function openFresh(page: Page) {
  await page.goto(WORKBENCH)
  await expect(page.getByRole('heading', {name: 'What will the worker do?'})).toBeVisible()
}

function observation(page: Page) {
  return page.locator('#observation')
}

test('an uncertain prediction, both checks, a revision, a call and a kept check that reopens and exports', async ({page}) => {
  await openFresh(page)
  await expect(page.getByText('Authored example', {exact: true})).toBeVisible()
  await expect(page.getByText('No check has run yet.')).toBeVisible()
  await expect(observation(page)).not.toContainText('Still waiting')
  await expect(page.locator('#call')).not.toContainText('Still waiting')
  await shot(page, 'desktop-01-open')

  await page.getByLabel('The worker keeps running').check()
  await page.getByRole('button', {name: 'Guessing'}).click()
  await page.getByRole('textbox', {name: 'Why, in a few words (optional)'}).fill('shield detaches it, I think')
  await page.getByRole('button', {name: 'Record prediction'}).click()
  await expect(page.getByText('Before any evidence')).toBeVisible()
  await expect(page.locator('#prediction')).toContainText('The worker keeps running')
  await expect(page.locator('#prediction')).toContainText('Guessing')

  await page.getByRole('button', {name: 'Run Normal completion'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Normal completion'})).toBeVisible()
  await expect(observation(page)).toContainText('Unresolved')
  await expect(observation(page)).toContainText('This check never cancels the request, so it cannot settle the question.')
  await expect(observation(page)).toContainText('Both versions behave the same here')
  await expect(observation(page)).toContainText('Fresh execution')
  await shot(page, 'desktop-02-normal')

  await page.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 2 · Cancel after the worker starts'})).toBeVisible()
  await expect(observation(page)).toContainText('Contradicted')
  await expect(observation(page)).toContainText('When the request finished, its worker was still waiting.')
  await expect(observation(page).getByRole('row', {name: /Worker when the request finished/})).toContainText('Still waiting')
  await expect(observation(page).getByRole('row', {name: /Worker when the request finished/})).toContainText('Cancelled')
  await expect(observation(page)).toContainText('You expected, before any evidence: The worker keeps running · Guessing.')
  await expect(page.locator('#call')).toContainText('On this path the observation differs from C1.')
  await shot(page, 'desktop-03-cancel')

  await observation(page).getByText('Provenance and trace').click()
  await expect(observation(page)).toContainText('python3 -I check.py')
  await expect(observation(page).locator('.trace').first()).toContainText('request cancelled')
  await shot(page, 'desktop-04-provenance')

  await observation(page).getByRole('button', {name: /1 · normal/}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Normal completion'})).toBeVisible()
  await observation(page).getByRole('button', {name: /2 · cancel/}).click()

  await page.getByRole('button', {name: 'Revise your expectation'}).click()
  await page.getByLabel('The worker keeps running').last().check()
  await page.getByRole('button', {name: 'Confident'}).click()
  await page.getByRole('button', {name: 'Add revision'}).click()
  await expect(page.getByText('Revision 1 · after run 2')).toBeVisible()
  await expect(page.locator('.expectancy--original')).toContainText('Guessing')

  await page.getByRole('textbox', {name: 'Reason for your call (optional)'}).fill('C1 is not met while the request owns the worker')
  await page.getByRole('button', {name: 'Request changes'}).click()
  await expect(page.locator('#call')).toContainText('Request changes')
  await expect(page.locator('.next-step')).toContainText('Keep the check')

  await page.getByRole('button', {name: 'Keep this check'}).click()
  await expect(observation(page).getByRole('link', {name: 'open the record →'})).toBeVisible()
  await shot(page, 'desktop-05-kept')

  await page.reload()
  await expect(observation(page)).toContainText('Recorded execution')
  await expect(page.getByText('Revision 1 · after run 2')).toBeVisible()

  await observation(page).getByRole('link', {name: 'open the record →'}).click()
  await expect(page).toHaveURL(/\/checks\/[0-9a-f-]+$/)
  await expect(page.getByRole('heading', {name: 'When the request is cancelled after its worker starts, is the worker cancelled too?'})).toBeVisible()
  await expect(page.getByText('Current. The code under review, the harness and the interpreter match this record.')).toBeVisible()
  await expect(page.getByText(/The worker keeps running · Guessing · “shield detaches it, I think” · recorded before any check ran/)).toBeVisible()
  await expect(page.getByText('Revision 1 after run 2: The worker keeps running · Confident')).toBeVisible()
  await expect(page.getByText('Your call when this was kept: Request changes')).toBeVisible()

  await page.getByRole('button', {name: 'Reproduce now'}).click()
  await expect(page.getByText('Reproduced the recorded observation.')).toBeVisible()
  await shot(page, 'desktop-06-check-record', true)

  const recordDownload = page.waitForEvent('download')
  await page.getByRole('link', {name: 'Evidence record'}).click()
  expect((await recordDownload).suggestedFilename()).toMatch(/^licode_check_[0-9a-f]{8}\.json$/)
  const scriptDownload = page.waitForEvent('download')
  await page.getByRole('link', {name: 'Check file'}).click()
  expect((await scriptDownload).suggestedFilename()).toMatch(/^licode_check_[0-9a-f]{8}\.py$/)

  await page.goto('/checks')
  await expect(page.getByRole('heading', {name: 'Evidence you kept.'})).toBeVisible()
  await expect(page.locator('.corpus-row')).toHaveCount(1)
  await expect(page.locator('.corpus-row')).toContainText('Contradicted')
})

test('a skipped prediction, an execution failure, an edit that makes evidence stale, and a restore', async ({page}) => {
  await openFresh(page)
  await page.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()
  await expect(page.getByText('No prediction is recorded.')).toBeVisible()
  await page.getByRole('button', {name: 'Skip and run'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Cancel after the worker starts'})).toBeVisible()
  await expect(page.locator('#prediction')).toContainText('Skipped')
  await expect(observation(page)).toContainText('You skipped the prediction, so there is no earlier expectation to set this against.')

  await page.getByRole('button', {name: 'Edit run_request'}).click()
  const editor = page.getByRole('textbox', {name: 'Edit run_request'})
  await expect(editor).toBeFocused()
  await editor.fill('async def run_request(worker, audit):\n    import os\n')
  await page.keyboard.press('Control+Enter')
  await expect(page.getByText('Line 2 uses Import, which this check does not run.')).toBeVisible()

  await editor.fill(TYPO)
  await page.getByRole('button', {name: /Save snapshot/}).click()
  await expect(page.locator('.snapshot-chip')).toContainText('your edit')
  await expect(observation(page).locator('.stale-note')).toContainText('The code under review changed after this run.')
  await expect(page.locator('.next-step')).toContainText('Your runs belong to an earlier snapshot.')
  await shot(page, 'desktop-07-stale')

  await page.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 2 · Cancel after the worker starts'})).toBeVisible()
  await expect(observation(page)).toContainText('Unresolved')
  await expect(observation(page)).toContainText("The proposed request raised NameError: name 'tsk' is not defined before cancellation could be observed.")
  await expect(page.locator('.next-step')).toContainText('The last run observed nothing about the question.')
  await shot(page, 'desktop-08-failure')

  await page.getByRole('button', {name: 'Restore proposed'}).click()
  await expect(page.locator('.snapshot-chip')).toContainText('proposed')
  await observation(page).getByRole('button', {name: /1 · cancel/}).click()
  await expect(observation(page).locator('.stale-note')).toHaveCount(0)
  await observation(page).getByRole('button', {name: /2 · cancel/}).click()
  await expect(observation(page).locator('.stale-note')).toContainText('The code under review changed after this run.')
})

test('the workbench is reachable from home and the carry screen, and keeps position across code views', async ({page}) => {
  await page.goto('/items/grpc-xds-cache-retention')
  await expect(page.getByRole('heading', {name: 'Your call'})).toBeVisible()
  await page.keyboard.press('1')
  await expect(page.getByRole('heading', {name: 'Judgment locked'})).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('button', {name: 'Take this to your own code'}).click()
  await expect(page.getByText('The same move on a pending change')).toBeVisible()
  await page.getByRole('button', {name: 'Not now'}).click()
  await page.getByRole('link', {name: 'Investigate →'}).click()
  await expect(page).toHaveURL(WORKBENCH)

  await page.goto('/')
  await expect(page.getByRole('heading', {name: 'Shield the model worker while a request waits'})).toBeVisible()
  await page.getByRole('button', {name: 'Investigate'}).click()
  await expect(page).toHaveURL(WORKBENCH)

  await page.getByRole('tab', {name: 'Check harness'}).click()
  const harness = page.getByLabel('checks/probe.py')
  await harness.evaluate((element) => {
    element.scrollTop = 400
  })
  await page.getByRole('tab', {name: 'Caller'}).click()
  await expect(page.getByLabel('service/handler.py')).toContainText('worker = ModelWorker(prompt)')
  await page.getByRole('tab', {name: 'Check harness'}).click()
  expect(await harness.evaluate((element) => element.scrollTop)).toBe(400)
})

test('the workbench works from the keyboard', async ({page}) => {
  await openFresh(page)
  await page.locator('body').click({position: {x: 5, y: 300}})
  await page.keyboard.press(']')
  await expect(page.getByRole('tab', {name: 'Caller'})).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('[')
  await expect(page.getByRole('tab', {name: 'Change'})).toHaveAttribute('aria-selected', 'true')

  await page.getByRole('tab', {name: 'Change'}).focus()
  await page.keyboard.press('ArrowRight')
  await expect(page.getByRole('tab', {name: 'Caller'})).toBeFocused()
  await page.keyboard.press('End')
  await expect(page.getByRole('tab', {name: 'Check harness'})).toHaveAttribute('aria-selected', 'true')

  await page.getByLabel('The worker is cancelled').focus()
  await page.keyboard.press('Space')
  await page.keyboard.press('ArrowDown')
  await expect(page.getByLabel('The worker keeps running')).toBeChecked()
  await page.getByRole('button', {name: 'Record prediction'}).focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('#checks')).toBeFocused()

  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', {name: 'Run Normal completion'})).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', {name: 'Run Cancel after the worker starts'})).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#observation-heading')).toBeFocused()
  await expect(page.locator('#observation-heading')).toHaveText('Run 1 · Cancel after the worker starts')
  await shot(page, 'desktop-09-keyboard')
})

test('the workbench and a kept check fit a narrow screen', async ({page}) => {
  await page.setViewportSize({width: 375, height: 812})
  await openFresh(page)
  await shot(page, 'narrow-01-open', true)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await page.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()
  await expect(observation(page)).toContainText('Contradicted')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await shot(page, 'narrow-02-cancel', true)

  await page.getByRole('button', {name: 'Keep this check'}).click()
  await observation(page).getByRole('link', {name: 'open the record →'}).click()
  await expect(page.getByRole('button', {name: 'Reproduce now'})).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await shot(page, 'narrow-03-check', true)
})
