import {readFileSync} from 'node:fs'
import {expect, test, type Page} from '@playwright/test'

const CANCELLATION = '/investigate/inference-request-cancellation'
const TENANT = '/investigate/tenant-profile-cache'
const SHOTS = process.env.LICODE_SHOTS
const nav = (page: Page) => page.getByRole('navigation', {name: 'Primary navigation'})
const TYPO = `async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(tsk)
    except asyncio.CancelledError:
        audit.append("request cancelled")
        raise
`
const DIRECT_AWAIT = `async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await task
    except asyncio.CancelledError:
        audit.append("request cancelled")
        raise
`

async function shot(page: Page, name: string, fullPage = false) {
  if (SHOTS) await page.screenshot({path: `${SHOTS}/${name}.png`, fullPage})
}

async function open(page: Page, path: string) {
  await page.goto(path)
  await expect(page.getByRole('heading', {name: 'Your prediction'})).toBeVisible()
  await expect(page).toHaveURL(/investigation=[0-9a-f-]{36}/)
}

function observation(page: Page) {
  return page.locator('#observation')
}

async function run(page: Page, label: string, number: number) {
  await page.getByRole('button', {name: `Run ${label}`}).click()
  await expect(observation(page).getByRole('heading', {name: `Run ${number} · ${label}`})).toBeVisible()
}

async function edit(page: Page, source: string) {
  await page.getByRole('button', {name: /^Edit /}).click()
  const editor = page.getByRole('textbox', {name: 'Edit the reviewed function'})
  await expect(editor).toBeFocused()
  await editor.fill(source)
  await page.getByRole('button', {name: /Save snapshot/}).click()
  await expect(editor).toHaveCount(0)
}

test('a new user practises, follows the motif into a related investigation, keeps evidence, and finds both again', async ({page}) => {
  await page.goto('/')
  await expect(page.getByRole('heading', {name: 'Two ways to review a change.'})).toBeVisible()
  await expect(page.getByText('Pick up where you left off')).toHaveCount(0)
  await shot(page, 'journey-01-home-new', true)

  await page.goto('/items/grpc-xds-cache-retention')
  await page.getByRole('tab', {name: 'Caller'}).click()
  await expect(page.getByRole('tabpanel', {name: 'Caller'})).not.toHaveText('Loading…')
  await page.keyboard.press('[')
  await expect(page.getByRole('tab', {name: 'Change', exact: true})).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('2')
  await expect(page.getByRole('heading', {name: 'Call locked'})).toBeVisible()
  await page.getByRole('tab', {name: 'Test'}).click()
  await expect(page.getByText('Context stays readable after your call. Opening it now is not recorded.')).toBeVisible()
  await expect(page.getByRole('tabpanel', {name: 'Test'})).not.toHaveText('Loading…')
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(/\/reveal$/)
  await page.getByRole('button', {name: /Read the change and its context again/}).click()
  await expect(page.getByRole('tab', {name: 'Caller'})).toBeVisible()
  await page.getByRole('button', {name: 'Take this to your own code'}).click()
  await expect(page.getByText('The same question on a pending change')).toBeVisible()
  await shot(page, 'journey-02-carry-related', true)
  await page.getByRole('button', {name: 'Not now'}).click()
  await page.getByRole('link', {name: 'Investigate →'}).click()

  await expect(page).toHaveURL(/\/investigate\/inference-request-cancellation\?investigation=/)
  await expect(page.getByRole('heading', {name: 'Your prediction'})).toBeVisible()
  await page.getByLabel('The worker keeps running').check()
  await page.getByRole('button', {name: 'Leaning'}).click()
  await page.getByRole('button', {name: 'Record prediction'}).click()
  await run(page, 'Cancel after the worker starts', 1)
  await page.getByRole('button', {name: 'Request changes'}).click()
  await expect(page.locator('#call')).toContainText('Request changes on proposed')
  await expect(page.locator('.next-step')).toContainText('Keep the check')
  await page.locator('.next-step').getByRole('button', {name: 'Keep run 1'}).click()
  await expect(observation(page).getByRole('link', {name: 'open the record →'})).toBeVisible()

  await nav(page).getByRole('link', {name: 'History'}).click()
  await expect(nav(page).getByRole('link', {name: 'History'})).toHaveAttribute('aria-current', 'page')
  await expect(page.getByRole('heading', {name: /Investigations · 1 · 1 kept check/})).toBeVisible()
  await expect(page.getByRole('heading', {name: 'Practice · 1 call'})).toBeVisible()
  await expect(page.getByText('Kept · Cancel after the worker starts · contradicted')).toBeVisible()
  await expect(page.getByText('You said Request changes.')).toBeVisible()
  await shot(page, 'journey-03-history', true)

  await nav(page).getByRole('link', {name: 'Home'}).click()
  await expect(page.getByText('You carried this from practice')).toBeVisible()
  await expect(page.getByText('1 check kept')).toBeVisible()
  await nav(page).getByRole('link', {name: 'History'}).click()
  await page.getByRole('link', {name: 'Patterns'}).click()
  await expect(page).toHaveURL('/patterns')
  await expect(nav(page).getByRole('link', {name: 'History'})).toHaveAttribute('aria-current', 'page')
  await expect(page.getByText(/Practice · 1 call on historical changes/)).toBeVisible()
  await expect(page.getByText('Investigations with at least one step')).toBeVisible()
})

test('unfinished work is resumed from Home in the state it was left, including an unsaved draft', async ({page}) => {
  await open(page, TENANT)
  await page.getByLabel('Each tenant gets its own profile').check()
  await page.getByRole('button', {name: 'Record prediction'}).click()
  await run(page, 'One tenant asks twice', 1)
  await run(page, 'Two tenants, same user id', 2)
  await observation(page).getByRole('button', {name: /1 · one tenant asks twice/}).click()
  await expect(page).toHaveURL(/run=1/)
  const workbench = page.url()

  await page.getByRole('button', {name: 'Edit get_profile'}).click()
  await page.getByRole('textbox', {name: 'Edit the reviewed function'}).fill('def get_profile(cache, store, tenant_id, user_id):\n    return None\n')
  await page.keyboard.press('Escape')
  await expect(page.getByText(/Unsaved draft from/)).toBeVisible()

  await nav(page).getByRole('link', {name: 'Home'}).click()
  await expect(page.getByText('Pick up where you left off')).toBeVisible()
  const row = page.locator('.activity-row').filter({hasText: 'Cache profile lookups'})
  await expect(row).toContainText('Evidence gathered, no current call')
  await expect(row).toContainText('latest settling run contradicted')
  await shot(page, 'journey-04-home-continue', true)
  await row.getByRole('link', {name: 'Cache profile lookups to cut store round trips'}).click()

  await expect(page).toHaveURL(/investigation=/)
  const resumed = page.url()
  await expect(observation(page).getByRole('heading', {name: 'Run 2 · Two tenants, same user id'})).toBeVisible()
  await page.goBack()
  await expect(page).toHaveURL('/')
  await page.goForward()
  await expect(page).toHaveURL(resumed)
  await page.reload()
  await expect(observation(page).getByRole('heading', {name: 'Run 2 · Two tenants, same user id'})).toBeVisible()
  await expect(page.getByText(/Unsaved draft from/)).toBeVisible()
  await expect(page.getByText(/It is not a snapshot and has not run/)).toBeVisible()
  await expect(page.locator('.snapshot-chip')).toContainText('proposed')

  await page.goto(workbench)
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · One tenant asks twice'})).toBeVisible()
  await page.getByRole('button', {name: 'Discard draft'}).click()
  await expect(page.getByText(/Unsaved draft from/)).toHaveCount(0)
  await page.reload()
  await expect(page.getByText(/Unsaved draft from/)).toHaveCount(0)
})

test('an approval of one snapshot is not carried to the next and must be reaffirmed', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 720})
  await open(page, CANCELLATION)
  await page.getByLabel('The worker is cancelled').check()
  await page.getByRole('button', {name: 'Record prediction'}).click()
  await edit(page, DIRECT_AWAIT)
  await run(page, 'Cancel after the worker starts', 1)
  await expect(observation(page)).toContainText('Supported')
  await expect(observation(page).locator('.ran-code')).toContainText('return await task')
  await expect(observation(page).locator('.ran-code')).toBeInViewport()
  await expect(observation(page).locator('.claim-reason')).toBeInViewport()
  await page.getByRole('textbox', {name: 'Reason for your call (optional)'}).fill('direct await cancels the worker')
  await page.getByRole('button', {name: 'Merge'}).click()
  await expect(page.locator('#call')).toContainText('Merge on edited')

  await page.getByRole('button', {name: 'Restore proposed'}).click()
  await expect(page.locator('#call')).toContainText('It stays in history and does not approve proposed')
  await expect(page.locator('#call').getByRole('button', {name: 'Reaffirm Merge'})).toBeVisible()
  await run(page, 'Cancel after the worker starts', 2)
  await expect(observation(page)).toContainText('Contradicted')
  await expect(observation(page).locator('.ran-code')).toContainText('asyncio.shield(task)')
  await expect(page.locator('.next-step')).toContainText('Your Merge call covers earlier code.')
  await expect(observation(page).locator('.claim-reason')).toBeInViewport()
  await expect(observation(page).locator('.ran-code')).toBeInViewport()
  await shot(page, 'journey-05-reaffirm-720')

  await observation(page).getByRole('button', {name: 'Keep this check'}).click()
  await observation(page).getByRole('link', {name: 'open the record →'}).click()
  await expect(page.getByText('No call covered this code when it was kept.')).toBeVisible()
  await expect(page.getByText(/Calls on other code, kept as history: Merge on edited/)).toBeVisible()
  await shot(page, 'journey-06-record-no-call', true)

  await page.getByRole('button', {name: 'Back to run 2'}).click()
  await expect(page).toHaveURL(/run=2/)
  await expect(observation(page).getByRole('heading', {name: 'Run 2 · Cancel after the worker starts'})).toBeVisible()
  await page.locator('.next-step').getByRole('button', {name: 'Reaffirm Merge'}).click()
  await expect(page.locator('#call')).toContainText('Merge on proposed')
  await expect(page.locator('#call')).toContainText('Earlier calls · 1')
})

test('an investigation-only user sees accurate Home, History, Patterns and kept checks', async ({page}) => {
  await open(page, CANCELLATION)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await run(page, 'Normal completion', 1)
  await expect(observation(page)).toContainText('This check never cancels the request, so it cannot settle the question.')
  await page.getByRole('button', {name: 'Need more context'}).click()

  await page.goto('/patterns')
  await expect(page.getByText('No practice calls in this browser yet.')).toBeVisible()
  await expect(page.getByText('No calls in this browser yet.')).toHaveCount(0)
  await expect(page.getByRole('row', {name: /Calls made/})).toContainText('1, 0 now covering earlier code')
  await expect(page.getByRole('row', {name: /Predictions skipped/})).toContainText('1')

  await page.goto('/history')
  await expect(page.getByText('No practice calls yet. Each one is set against a recorded outcome.')).toBeVisible()
  await expect(page.locator('.activity-row')).toContainText('Call made, evidence not kept')
  await expect(page.locator('.activity-row')).toContainText('Your call: Need more context')

  await page.goto('/checks')
  await expect(page).toHaveURL('/history')
  await page.goto('/')
  await expect(page.locator('.activity-row')).toHaveCount(1)
  await expect(page.getByText('0 of 8 judged in this browser')).toBeVisible()
})

test('starting over keeps earlier work reachable, and the tenant case speaks only about tenants', async ({page}) => {
  await open(page, TENANT)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await run(page, 'Two tenants, same user id', 1)
  await expect(observation(page)).toContainText('Tenant globex received a profile loaded for acme.')
  await expect(observation(page).getByRole('row', {name: /globex asks for user 7/})).toContainText("Got acme's profile")
  const first = page.url()

  await page.getByRole('button', {name: 'Start over'}).click()
  await expect(page.getByRole('heading', {name: 'Your prediction'})).toBeVisible()
  await expect(page).not.toHaveURL(first)
  await expect(page.locator('#kept')).toContainText('Earlier investigations of this case · 1')
  const body = (await page.locator('main').innerText()).toLowerCase()
  for (const word of ['worker', 'cancel', 'asyncio']) expect(body).not.toContain(word)

  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await expect(page.locator('#prediction')).toContainText('Skipped')

  await page.goBack()
  await expect(page).toHaveURL(first)
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Two tenants, same user id'})).toBeVisible()
  await page.goto('/investigate')
  await expect(page.getByRole('link', {name: /investigations in your history/})).toBeVisible()
})

test('a kept check exports and reproduces for either case', async ({page}) => {
  await open(page, TENANT)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await run(page, 'Two tenants, same user id', 1)
  await observation(page).getByRole('button', {name: 'Keep this check'}).click()
  await observation(page).getByRole('link', {name: 'open the record →'}).click()
  await expect(page.getByRole('heading', {name: /does each receive its own tenant's profile/})).toBeVisible()
  await page.getByRole('button', {name: 'Reproduce now'}).click()
  await expect(page.getByText('Reproduced the recorded observation.')).toBeVisible()
  const recordDownload = page.waitForEvent('download')
  await page.getByRole('link', {name: 'Evidence record'}).click()
  const record = JSON.parse(readFileSync(await (await recordDownload).path(), 'utf8'))
  expect(record.requirement.id).toBe('T1')
  expect(record.decision).toBeNull()
  const scriptDownload = page.waitForEvent('download')
  await page.getByRole('link', {name: 'Check file'}).click()
  expect((await scriptDownload).suggestedFilename()).toMatch(/^licode_check_[0-9a-f]{8}\.py$/)
  const text = (await page.locator('main').innerText()).toLowerCase()
  for (const word of ['worker', 'asyncio']) expect(text).not.toContain(word)
})

test('an execution failure stays unresolved and stale evidence returns when the source is restored', async ({page}) => {
  await open(page, CANCELLATION)
  await page.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()
  await page.getByRole('button', {name: 'Skip and run'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Cancel after the worker starts'})).toBeVisible()
  await edit(page, TYPO)
  await expect(observation(page).locator('.stale-note')).toContainText('The code under review changed after this run.')
  await run(page, 'Cancel after the worker starts', 2)
  await expect(observation(page)).toContainText("The proposed request raised NameError: name 'tsk' is not defined")
  await expect(page.locator('.next-step')).toContainText('The last run observed nothing about the question.')
  await page.getByRole('button', {name: 'Restore proposed'}).click()
  await observation(page).getByRole('button', {name: /^1 ·/}).click()
  await expect(observation(page).locator('.stale-note')).toHaveCount(0)
})

test('the workbench works from the keyboard', async ({page}) => {
  await open(page, CANCELLATION)
  await page.locator('body').click({position: {x: 5, y: 300}})
  await page.keyboard.press(']')
  await expect(page.getByRole('tab', {name: 'Caller'})).toHaveAttribute('aria-selected', 'true')
  await page.getByRole('tab', {name: 'Caller'}).focus()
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
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', {name: 'Run Cancel after the worker starts'})).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('#observation-heading')).toBeFocused()
})

test('narrow screens keep one order and switch between code, evidence and call without losing position', async ({page}) => {
  await page.setViewportSize({width: 375, height: 812})
  await open(page, TENANT)
  await expect(page.locator('.section-switcher')).toBeVisible()
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await run(page, 'Two tenants, same user id', 1)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await page.getByRole('tab', {name: 'Caller'}).click()
  await page.locator('.section-switcher').getByRole('button', {name: 'Call'}).click()
  await expect(page.locator('#call')).toBeInViewport()
  await page.locator('.section-switcher').getByRole('button', {name: 'Code'}).click()
  await expect(page.getByRole('tab', {name: 'Caller'})).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('tab', {name: 'Caller'})).toBeInViewport()
  await shot(page, 'journey-07-narrow', true)
  for (const path of ['/', '/investigate', '/history', '/patterns']) {
    await page.goto(path)
    await expect(page.locator('.chrome')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  }
})

test('a page made stale by another tab cannot approve unseen code, keeps the note, and resubmits deliberately', async ({page, context}) => {
  await open(page, CANCELLATION)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await edit(page, DIRECT_AWAIT)
  await run(page, 'Cancel after the worker starts', 1)
  await expect(observation(page)).toContainText('Supported')

  const other = await context.newPage()
  await other.goto(page.url())
  await other.getByRole('button', {name: 'Restore proposed'}).click()
  await expect(other.locator('.snapshot-chip')).toContainText('proposed')

  await page.getByRole('textbox', {name: 'Reason for your call (optional)'}).fill('direct await cancels the worker')
  await page.getByRole('button', {name: 'Merge'}).click()
  const banner = page.locator('.conflict-banner')
  await expect(banner).toContainText('This page was out of date, so nothing was recorded.')
  await expect(banner).toContainText('The code under review changed since this page was loaded.')
  await expect(page.getByRole('textbox', {name: 'Reason for your call (optional)'})).toHaveValue('direct await cancels the worker')
  await expect(page.locator('.snapshot-chip')).toContainText('edited')
  await shot(page, 'journey-08-conflict')

  await banner.getByRole('button', {name: 'Show the current state'}).click()
  await expect(banner).toHaveCount(0)
  await expect(page.locator('.snapshot-chip')).toContainText('proposed')
  await expect(page.getByRole('textbox', {name: 'Reason for your call (optional)'})).toHaveValue('direct await cancels the worker')
  await expect(page.locator('#call')).toContainText('No run on this code has settled the question yet.')

  await run(page, 'Cancel after the worker starts', 2)
  await expect(observation(page)).toContainText('Contradicted')
  await page.getByRole('textbox', {name: 'Reason for your call (optional)'}).fill('the shielded worker keeps running')
  await page.getByRole('button', {name: 'Request changes'}).click()
  await expect(page.locator('#call')).toContainText('Request changes on proposed')
  await other.close()
})

test('a command still in flight when the engineer moves to another investigation never touches it', async ({page}) => {
  await open(page, TENANT)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await run(page, 'One tenant asks twice', 1)
  const tenantUrl = page.url()

  await open(page, CANCELLATION)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  const cancellationUrl = page.url()
  let release = () => {}
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route('**/commands', async (route) => {
    await held
    await route.continue()
  })
  await page.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()

  await page.getByRole('link', {name: 'All investigations'}).click()
  await page.getByRole('button', {name: 'Resume'}).nth(1).click()
  await expect(page).toHaveURL(tenantUrl.replace(/&run=\d+/, ''))
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · One tenant asks twice'})).toBeVisible()
  await expect(page.getByRole('button', {name: 'Run Two tenants, same user id'})).toBeEnabled()

  const finished = page.waitForResponse((response) => response.url().endsWith('/commands'))
  release()
  await finished
  await page.unroute('**/commands')
  await expect(page).toHaveURL(tenantUrl.replace(/&run=\d+/, ''))
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · One tenant asks twice'})).toBeVisible()
  await expect(observation(page).locator('.provenance-chip')).toContainText('Recorded execution')

  await page.goto(cancellationUrl)
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Cancel after the worker starts'})).toBeVisible()
  await expect(observation(page).locator('.provenance-chip')).toContainText('Recorded execution')
})
