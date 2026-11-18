import {asReviewer, expect, freshContext, person, test, throughProvider, chooseInDialog, skipWelcome, type Choice} from './support'
import type {Page} from '@playwright/test'

const SHOTS = process.env.LICODE_SHOTS
const JOURNEY = '/journeys/cancel-cleanly'
const CASES = ['shield-keeps-worker', 'fire-and-forget-audit', 'swallowed-cancellation', 'taskgroup-batch', 'shutdown-before-cleanup']

const call = (page: Page) => page.getByRole('region', {name: 'Make your call'})
const kept = (page: Page) => page.getByRole('region', {name: 'Your call'})
const unwind = (page: Page) => page.locator('.unwind')
const journeyEntry = (page: Page) => page.getByRole('region', {name: 'Cancel cleanly'})
const requestsEntry = (page: Page) => page.getByRole('region', {name: 'Where credentials go'})
const REQUESTS = '/journeys/requests-credentials'

async function shot(page: Page, name: string, fullPage = false) {
  if (!SHOTS) return
  await page.screenshot({path: `${SHOTS}/${name}.png`, fullPage, animations: 'disabled'})
}

async function noSidewaysScroll(page: Page) {
  const width = page.viewportSize()?.width ?? 0
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

async function choose(page: Page, key: string) {
  if ((page.viewportSize()?.width ?? 0) < 768) {
    const reveal = call(page).getByRole('button', {name: 'Choose a direction'})
    await expect(reveal).toBeVisible()
    await reveal.click()
  }
  await expect(call(page).getByRole('button', {name: /^Keep my call|^Sign in to keep my call/})).toBeVisible()
  await page.keyboard.press(key)
}

async function keepWith(page: Page, key: string) {
  await choose(page, key)
  await call(page).getByRole('button', {name: 'Keep my call'}).click()
  await expect(page.locator('#unwind-heading')).toBeFocused()
}

async function signInFromCall(page: Page, subject: string, choice: Choice) {
  const chosen = await call(page).locator('.journey-direction:has(input:checked) .journey-direction-label').innerText()
  await call(page).getByRole('button', {name: 'Sign in to keep my call'}).click()
  await expect(page.getByRole('dialog').locator('.sign-in-answer')).toHaveText(chosen)
  await chooseInDialog(page, choice)
  await throughProvider(page, subject)
  await skipWelcome(page)
  await expect(page.getByRole('button', {name: `Account: ${subject}@example.test`})).toBeVisible()
  await expect(call(page).getByRole('button', {name: 'Keep my call'})).toBeFocused()
}

async function exportedCalls(page: Page) {
  const exported = await page.request.get('/api/account/export')
  return (await exported.json()).case_attempts as Array<{case: string; direction: string; note: string | null; correct?: boolean}>
}

async function blockOrder(page: Page) {
  return page.evaluate(() =>
    ['.journey-kept', '.unwind', '.journey-code'].map((selector) => document.querySelector(selector)?.getBoundingClientRect().top ?? -1),
  )
}

async function movingInColumn(page: Page) {
  return page.evaluate(
    () =>
      document.getAnimations().filter((animation) => {
        const target = (animation.effect as KeyframeEffect | null)?.target
        if (animation.playState !== 'running') return false
        return target instanceof Element && target.closest('.journey-column, .workspace-header') !== null
      }).length,
  )
}

test('a learner starts the journey, keeps a call on each case, leaves, returns and finishes it', async ({page}) => {
  test.setTimeout(120_000)
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/')
  await expect(requestsEntry(page).getByRole('img', {name: '0/4 completed'})).toBeVisible()
  await expect(requestsEntry(page)).not.toContainText('streak')
  await shot(page, 'home-new')
  await requestsEntry(page).getByRole('link', {name: 'Cancel cleanly'}).click()

  await expect(page).toHaveURL(new RegExp(`/cases/${CASES[0]}$`))
  await expect(page.getByRole('heading', {level: 1, name: 'Shield the model worker while a request waits'})).toBeVisible()
  await expect(page.getByRole('tab', {name: 'Change'})).toHaveAttribute('aria-selected', 'true')
  await expect(call(page).locator('.journey-call-count[aria-label="Case 1 of 5"]')).toBeAttached()
  await expect(call(page).getByRole('radio')).toHaveCount(4)
  await expect(page.getByRole('button', {name: 'Show a hint'})).toHaveCount(0)
  await expect(unwind(page)).toHaveCount(0)
  await page.getByRole('tab', {name: 'Caller'}).click()
  await expect(page.getByLabel('service/handler.py')).toBeVisible()
  await page.getByRole('tab', {name: 'Change'}).click()
  await choose(page, '2')
  await call(page).getByRole('textbox', {name: 'Your condition or concern (optional)'}).fill('Only if shutdown still cancels it')
  await shot(page, 'exercise-question')
  await signInFromCall(page, person('learner'), 'plain')

  await expect(call(page).getByRole('radio', {name: /Shield it, but give it an owner/})).toBeChecked()
  await expect(call(page).getByRole('textbox', {name: 'Your condition or concern (optional)'})).toHaveValue('Only if shutdown still cancels it')
  await call(page).getByRole('button', {name: 'Keep my call'}).click()
  await expect(page.locator('#unwind-heading')).toBeFocused()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(kept(page)).toContainText('Shield it, but give it an owner')
  await expect(kept(page)).toContainText('“Only if shutdown still cancels it”')
  await expect(page.getByRole('heading', {level: 2, name: 'What this code does'})).toBeVisible()
  await expect(unwind(page)).toContainText('Once another component holds the worker, the request no longer owns it alone')
  await expect(unwind(page).getByRole('img', {name: 'Worth keeping'})).toBeVisible()
  await expect(unwind(page).getByRole('img', {name: '1/5 completed'})).toBeVisible()
  await expect(unwind(page).getByRole('img', {name: '1-day streak'})).toBeVisible()
  await expect(unwind(page)).toContainText('Written for LiCode')
  await expect(unwind(page).getByRole('listitem', {name: 'Case 1, completed'})).toHaveClass(/is-arriving/)
  await expect(page.getByRole('button', {name: 'Try again'})).toHaveCount(0)
  await shot(page, 'exercise-unwind')

  await unwind(page).getByRole('list', {name: 'Lines this rests on'}).getByRole('button', {name: /^Show service\/inference\.py:\d+ in the change$/}).click()
  await expect(page.locator('tr.is-flashing')).toHaveCount(1)

  const me = await (await page.request.get('/api/me')).json()
  const again = await page.request.post(`/api/cases/${CASES[0]}/attempts`, {
    headers: {'X-CSRF-Token': me.csrf_token},
    data: {attempt_id: crypto.randomUUID(), direction: 'carry', opened_views: [], elapsed_ms: 1000},
  })
  expect(again.status()).toBe(409)

  await unwind(page).getByRole('button', {name: 'Next: case 2'}).click()
  await expect(page).toHaveURL(new RegExp(`/cases/${CASES[1]}$`))
  await choose(page, '3')
  await call(page).getByRole('button', {name: 'Keep my call'}).dblclick()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged'})).toBeVisible()
  await expect(unwind(page).getByRole('img', {name: '2/5 completed'})).toBeVisible()
  await expect(unwind(page).getByText('Adapted from a public change')).toBeHidden()
  await unwind(page).getByText('Source', {exact: true}).click()
  await expect(unwind(page).getByText('Adapted from a public change')).toBeVisible()
  const source = unwind(page).getByRole('link', {name: 'Pull request 9261', exact: true})
  await expect(source).toHaveAttribute('href', 'https://github.com/marimo-team/marimo/pull/9261')
  await expect(unwind(page).locator('.unwind-source + .unwind-quote').first()).toContainText('to ensure that this does not happen again')
  expect((await exportedCalls(page)).filter((entry) => entry.case === CASES[1])).toHaveLength(1)

  await page.reload()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged'})).toBeVisible()
  const [line, story, code] = await blockOrder(page)
  expect(line < story && story < code).toBe(true)
  expect(await movingInColumn(page)).toBe(0)
  expect(await exportedCalls(page)).toHaveLength(2)

  await page.goto('/')
  await expect(journeyEntry(page).getByRole('img', {name: '2/5 completed'})).toBeVisible()
  await expect(journeyEntry(page).getByRole('img', {name: '1-day streak'})).toBeVisible()
  await expect(journeyEntry(page)).toContainText('Where credentials go 0/4')
  await shot(page, 'home-returning')
  await page.reload()
  await journeyEntry(page).getByRole('button', {name: 'Continue with case 3'}).click()

  for (const key of CASES.slice(2)) {
    await expect(page).toHaveURL(new RegExp(`/cases/${key}$`))
    await keepWith(page, '1')
    const next = unwind(page).getByRole('button', {name: /^Next: case/})
    while ((await next.count()) === 0 && (await unwind(page).getByRole('button', {name: 'What happened next'}).count()) > 0) {
      await unwind(page).getByRole('button', {name: 'What happened next'}).click()
    }
    if (key !== CASES[CASES.length - 1]) await next.click()
  }
  await expect(unwind(page)).toContainText('Journey complete.')
  await expect(unwind(page)).not.toContainText('first time')
  await shot(page, 'exercise-finish')
  await unwind(page).getByRole('button', {name: 'See the finished journey'}).click()

  await expect(page).toHaveURL(new RegExp(`${JOURNEY}$`))
  await expect(page.getByRole('heading', {name: 'Journey complete.'})).toBeVisible()
  await expect(page.getByText(/correct first time/)).toHaveCount(0)
  await expect(page.getByRole('button', {name: 'Investigate the shield case'})).toBeVisible()
  await shot(page, 'journey-complete', true)

  const calls = await exportedCalls(page)
  expect(calls.map((entry) => entry.case)).toEqual(CASES)
  expect(calls.every((entry) => entry.correct === undefined)).toBe(true)
  await page.goto('/journeys')
  await expect(journeyEntry(page)).toContainText('Completed · Review a case')
})

test('keeping a call swaps Unwind into the code’s place in one motion and lands at the top', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 640})
  await asReviewer(page)
  await page.goto('/cases/shared-ssl-context')
  await expect(page.locator('.journey-code .illustration')).toBeVisible()
  await expect(async () => {
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
    await expect(call(page)).toHaveAttribute('data-docked', 'false', {timeout: 500})
  }).toPass()
  await page.evaluate(() => {
    const moved: string[] = []
    const original = Element.prototype.animate
    Object.assign(window, {moved})
    Element.prototype.animate = function (this: Element, ...args: Parameters<Element['animate']>) {
      moved.push(this.className)
      return original.apply(this, args)
    }
  })
  await choose(page, '2')
  await call(page).getByRole('button', {name: 'Keep my call'}).click()
  await expect(page.locator('#unwind-heading')).toBeFocused()
  const moved = await page.evaluate(() => (window as unknown as {moved: string[]}).moved)
  expect(moved).toEqual(expect.arrayContaining(['journey-code', 'journey-call-slot', 'journey-unwind-slot']))
  expect(moved.some((name) => name.includes('workspace-header'))).toBe(true)
  await expect.poll(() => movingInColumn(page)).toBe(0)
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
  const [line, story, code] = await blockOrder(page)
  expect(line < story && story < code).toBe(true)
  const heading = await page.locator('#unwind-heading').boundingBox()
  expect(heading && heading.y + heading.height < 900).toBe(true)
  await noSidewaysScroll(page)
  await shot(page, 'requests-unwind')
})

const DRAWING = /^How a verify=True request reaches its TLS context/

test('the drawing reads first, then points at its line in the code', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900})
  await asReviewer(page)
  await page.goto('/cases/redirect-auth-root-uri')
  const drawing = page.locator('.journey-code .illustration')
  const caption = drawing.locator('.illustration-caption[data-current="true"]')
  await expect(caption).toBeInViewport({ratio: 1})
  const captionBox = await caption.boundingBox()
  const boxesBox = await drawing.locator('.illustration-drawing').boundingBox()
  expect(captionBox && boxesBox && captionBox.y < boxesBox.y).toBe(true)
  await expect(page.getByRole('tab', {name: /Caller/}).locator('.code-tab-mark')).toBeVisible()
  await drawing.getByRole('button', {name: 'Next step'}).click()
  await drawing.getByRole('button', {name: 'Next step'}).click()
  await expect(page.locator('.diff-gutter-selected').first()).toBeAttached()
  await expect(page.getByRole('tab', {name: /Caller/}).locator('.code-tab-mark')).toHaveCount(0)
})

test('the shared context case draws its path before the call and its certificate path only after it', async ({page}) => {
  test.setTimeout(60_000)
  await page.setViewportSize({width: 1440, height: 900})
  await asReviewer(page)
  await page.goto('/cases/shared-ssl-context')
  const before = page.locator('.journey-code').getByRole('figure', {name: DRAWING})
  await expect(before).toBeVisible()
  const tabs = await page.getByRole('tablist', {name: 'Change and context'}).boundingBox()
  const drawn = await before.boundingBox()
  expect(tabs && drawn && drawn.x > tabs.x + tabs.width - 1).toBe(true)
  await expect(before.getByRole('button', {name: 'Before the change'})).toBeVisible()
  await before.getByRole('button', {name: 'After the change'}).click()
  await expect(before.getByRole('list', {name: 'Step 1 of 4'})).toBeVisible()
  await before.getByRole('button', {name: 'Next step'}).click()
  await before.getByRole('button', {name: 'Next step'}).click()
  await expect(before).toContainText('Every verify=True request is handed that context.')
  await expect(before.locator('[data-part="adapter"]')).toHaveClass(/is-lit/)
  await expect(page.locator('.is-warn')).toHaveCount(0)
  expect(await page.locator('.journey-work').innerText()).not.toContain('client.pem')
  expect(await page.locator('.journey-work .illustration-drawing svg').evaluate((svg) => svg.outerHTML)).not.toContain('client.pem')
  await before.getByRole('button', {name: /^Show src\/requests\/adapters\.py:\d+ in the change$/}).click()
  await expect(page.locator('tr.is-flashing')).toHaveCount(1)
  await shot(page, 'illustration-before-call')

  await choose(page, '1')
  await call(page).getByRole('button', {name: 'Keep my call'}).click()
  await expect(page.locator('#unwind-heading')).toBeFocused()
  await unwind(page).getByRole('button', {name: /A certificate crosses over/}).click()
  const after = unwind(page).getByRole('figure', {name: DRAWING})
  await expect(after).toContainText('With a client certificate')
  await expect(after.locator('.is-warn')).toHaveCount(0)
  await expect(after.locator('[data-part="server-cert"]')).toBeHidden()
  await after.getByRole('button', {name: 'Next step'}).click()
  await expect(after.locator('[data-part="server-cert"]')).toBeHidden()
  await expect(after.locator('[data-part="ctx-shared"]')).toHaveClass(/is-warn/)
  await after.getByRole('button', {name: 'Next step'}).click()
  await expect(after.locator('[data-part="server-cert"]')).toHaveClass(/is-warn/)
  await expect(after.locator('[data-part="server-cert"]')).toBeVisible()
  await expect(after).toContainText('client.pem')
  const ids = await page.evaluate(() => [...document.querySelectorAll('svg [id]')].map((element) => element.id))
  expect(new Set(ids).size).toBe(ids.length)
  await after.getByRole('button', {name: 'Previous step'}).click()
  await after.getByRole('button', {name: 'Show line 17 of urllib3'}).click()
  await expect(page.getByRole('tab', {name: 'urllib3'})).toHaveAttribute('aria-selected', 'true')
  await noSidewaysScroll(page)
  await shot(page, 'illustration-certificate')

  await page.setViewportSize({width: 390, height: 844})
  await page.reload()
  await unwind(page).getByRole('button', {name: /A certificate crosses over/}).click()
  await noSidewaysScroll(page)
  const code = await page.locator('.journey-code .illustration').boundingBox()
  const list = await page.getByRole('tablist', {name: 'Change and context'}).boundingBox()
  expect(code && list && code.y > list.y).toBe(true)
  await unwind(page).locator('.illustration').scrollIntoViewIfNeeded()
  await shot(page, 'mobile-illustration')
})

interface ServicePart {
  name: string
  signature: string
}

async function journeyScreens(page: Page) {
  await asReviewer(page)
  const home = await (await page.request.get('/api/home')).json()
  const keys: string[] = [home.journey.key, ...home.other_journeys.map((other: {key: string}) => other.key)]
  return keys.map((key) => ({url: `/journeys/${key}`, api: `/api/journeys/${key}`}))
}

async function serviceFits(page: Page, service: ServicePart[]) {
  const figure = page.getByRole('figure', {name: /The service/})
  const lines = figure.locator('.journey-service-signature')
  await expect(lines).toHaveText(service.map((part) => part.signature))
  await expect(figure.locator('.journey-service-role')).toHaveCount(0)
  await noSidewaysScroll(page)
  const band = await figure.locator('.tool-band').evaluate((element) => ({
    scrolls: element.scrollWidth <= element.clientWidth || getComputedStyle(element).overflowX === 'auto',
    right: element.getBoundingClientRect().right,
    wrapped: [...element.querySelectorAll('.journey-service-signature')].filter((line) => line.getClientRects().length > 1).length,
  }))
  expect(band).toEqual({scrolls: true, right: expect.any(Number), wrapped: 0})
  expect(band.right).toBeLessThanOrEqual(page.viewportSize()!.width)
}

test('every journey introduces its service as one line of code per part at both widths', async ({page}) => {
  for (const screen of await journeyScreens(page)) {
    const {journey} = (await (await page.request.get(screen.api)).json()) as {journey: {service: ServicePart[]}}
    const {service} = journey
    if (service.length === 0) continue
    expect(service).toHaveLength(4)
    for (const [width, height] of [[1280, 860], [375, 812]]) {
      await page.setViewportSize({width, height})
      await page.goto(screen.url)
      await serviceFits(page, service)
    }
  }
})

test('a signature longer than any today scrolls inside the band', async ({page}) => {
  const [screen] = await journeyScreens(page)
  const long = `async def run_request(${Array.from({length: 12}, (_, index) => `argument_${index}: int`).join(', ')}) -> str:`
  let service: ServicePart[] = []
  await page.route(`**${screen.api}`, async (route) => {
    const response = await route.fetch()
    const body = (await response.json()) as {journey: {service: ServicePart[]}}
    body.journey.service[1].signature = long
    service = body.journey.service
    await route.fulfill({response, json: body})
  })
  for (const [width, height] of [[1280, 860], [375, 812]]) {
    await page.setViewportSize({width, height})
    await page.goto(screen.url)
    await serviceFits(page, service)
  }
})

test('the journey page names only the cases reached, and counts the rest', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto(JOURNEY)
  await expect(page.getByRole('heading', {level: 1, name: 'Cancel cleanly'})).toBeVisible()
  await expect(page.getByRole('figure', {name: /The service/})).toContainText('run_request')
  const cases = page.getByRole('list', {name: 'Cases in this journey'}).getByRole('listitem')
  await expect(cases).toHaveCount(1)
  await expect(cases.nth(0)).toContainText('Next')
  await expect(page.getByRole('img', {name: '0/5 completed'}).first()).toBeVisible()
  await shot(page, 'journey-new', true)
  await cases.nth(0).getByRole('link').click()
  await expect(page).toHaveURL(new RegExp(`/cases/${CASES[0]}$`))
  await expect(page.getByRole('navigation', {name: 'Primary navigation'}).getByRole('link', {name: 'Journeys'})).toHaveAttribute(
    'aria-current',
    'page',
  )
})

test('progress stays quiet and fits a phone, and the swap respects reduced motion', async ({browser}) => {
  test.setTimeout(60_000)
  const context = await freshContext(browser)
  const page = await context.newPage()
  await page.setViewportSize({width: 375, height: 812})
  await page.emulateMedia({reducedMotion: 'reduce'})
  await page.goto('/')
  await expect(requestsEntry(page).getByRole('img', {name: '0/4 completed'})).toBeVisible()
  await noSidewaysScroll(page)
  await page.goto(JOURNEY)
  await expect(page.getByRole('button', {name: 'Start with case 1'})).toBeVisible()
  await noSidewaysScroll(page)
  await shot(page, 'mobile-journey', true)
  await page.goto(`/cases/${CASES[0]}`)
  await choose(page, '1')
  await noSidewaysScroll(page)
  await signInFromCall(page, person('phone'), 'plain')
  await call(page).getByRole('button', {name: 'Keep my call'}).click()
  await expect(page.locator('#unwind-heading')).toBeFocused()
  expect(await movingInColumn(page)).toBe(0)
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
  await noSidewaysScroll(page)
  await shot(page, 'mobile-unwind')
  await page.goto('/')
  await expect(journeyEntry(page).getByRole('img', {name: '1/5 completed'})).toBeVisible()
  await expect(journeyEntry(page).getByRole('img', {name: '1-day streak'})).toBeVisible()
  await noSidewaysScroll(page)
  await journeyEntry(page).scrollIntoViewIfNeeded()
  await shot(page, 'mobile-home')
  await context.close()
})

test('a learner works through Where credentials go and reads what happened to each change', async ({page}) => {
  test.setTimeout(120_000)
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/')
  await expect(requestsEntry(page)).toContainText('Other journeys: Cancel cleanly 0/5')
  await requestsEntry(page).getByRole('button', {name: 'Start the journey'}).click()

  await expect(page).toHaveURL(new RegExp('/cases/netrc-hostname-lookup$'))
  await expect(call(page).locator('.journey-call-count[aria-label="Case 1 of 4"]')).toBeAttached()
  await page.getByRole('tab', {name: 'Caller'}).click()
  await page.getByRole('tab', {name: 'Change'}).click()
  await choose(page, '1')
  await signInFromCall(page, person('credentials'), 'plain')
  await call(page).getByRole('button', {name: 'Keep my call'}).click()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged'})).toBeVisible()
  const events = unwind(page).getByRole('navigation', {name: 'Unwind events'}).getByRole('button')
  await expect(events).toHaveCount(3)
  await expect(unwind(page).getByRole('heading', {level: 3, name: 'The lookup moves to the hostname.'})).toBeVisible()
  await expect(unwind(page).getByRole('link', {name: 'Pull request 6965', exact: true})).toHaveAttribute('href', 'https://github.com/psf/requests/pull/6965')
  await expect(unwind(page).locator('.unwind-quote')).toContainText('no one on the team had sufficient permissions')
  await expect(unwind(page).getByRole('img', {name: 'Worth keeping'})).toHaveCount(0)
  await unwind(page).getByRole('button', {name: 'What happened next'}).click()
  await unwind(page).getByRole('button', {name: 'What happened next'}).click()
  await expect(unwind(page)).toContainText('You carried what shipped in Requests 2.32.4 as the fix for CVE-2024-47081.')
  await expect(unwind(page).getByRole('img', {name: 'Worth keeping'})).toBeVisible()
  await unwind(page).getByText('Source', {exact: true}).click()
  await expect(unwind(page).locator('.journey-source').getByRole('link')).toHaveAttribute('href', 'https://github.com/psf/requests/pull/6965/files')
  await shot(page, 'requests-record')
  await kept(page).getByRole('button', {name: 'Report this case'}).click()
  const report = page.getByRole('dialog', {name: 'Report this case'})
  await expect(report.getByLabel('More than one answer holds')).toHaveCount(0)
  await report.getByLabel('It needs too much context to decide').check()
  await report.getByRole('button', {name: 'Send'}).click()
  await expect(kept(page).getByRole('button', {name: 'Edit your report on this case'})).toBeVisible()

  await page.goto('/cases/redirect-auth-root-uri')
  await keepWith(page, '1')
  await expect(page.getByRole('heading', {level: 2, name: 'Merged, then fixed'})).toBeVisible()

  await page.goto('/cases/shared-ssl-context')
  await choose(page, '2')
  await call(page).getByRole('textbox', {name: 'Your condition or concern (optional)'}).fill('Only if certificates never reach it')
  await call(page).getByRole('button', {name: 'Keep my call'}).click()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged, then reverted'})).toBeVisible()
  await unwind(page).getByRole('button', {name: /A certificate crosses over/}).click()
  await expect(unwind(page).locator('.unwind-quote')).toHaveCount(2)
  await unwind(page).getByRole('button', {name: 'Show line 17 of urllib3'}).click()
  await expect(page.getByRole('tab', {name: 'urllib3'})).toHaveAttribute('aria-selected', 'true')
  await expect(page.locator('#view-urllib3-line-17')).toHaveClass(/is-cited/)
  await unwind(page).getByRole('button', {name: /The reuse is reverted/}).click()
  await expect(unwind(page)).toContainText('A maintainer drafted a version of this on 29 May 2024, and it never shipped.')

  await page.goto(REQUESTS)
  const cases = page.getByRole('list', {name: 'Cases in this journey'}).getByRole('listitem')
  await expect(cases).toHaveCount(4)
  await expect(cases.nth(1)).toContainText('Redirects')
  await page.goto('/')
  await expect(requestsEntry(page).getByRole('img', {name: '3/4 completed'})).toBeVisible()
  await page.goto('/journeys')
  await expect(requestsEntry(page)).toBeVisible()
  await expect(journeyEntry(page)).toBeVisible()
})

test('Unwind fits a phone', async ({browser}) => {
  test.setTimeout(60_000)
  const context = await freshContext(browser)
  const page = await context.newPage()
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/cases/shared-ssl-context')
  await noSidewaysScroll(page)
  await choose(page, '3')
  await signInFromCall(page, person('credentials-phone'), 'plain')
  await call(page).getByRole('button', {name: 'Keep my call'}).click()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged, then reverted'})).toBeVisible()
  await noSidewaysScroll(page)
  await shot(page, 'mobile-requests-unwind')
  await unwind(page).getByRole('button', {name: /A certificate crosses over/}).click()
  await unwind(page).locator('.unwind-card').scrollIntoViewIfNeeded()
  await noSidewaysScroll(page)
  await shot(page, 'mobile-requests-certificate')
  await context.close()
})
