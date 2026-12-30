import {asReviewer, expect, freshContext, person, test, throughProvider, chooseInDialog, skipWelcome} from './support'
import type {Page} from '@playwright/test'

const SHOTS = process.env.CODECOURT_SHOTS
const JOURNEY = '/journeys/cancel-cleanly'
const CASES = ['shield-keeps-worker', 'fire-and-forget-audit', 'swallowed-cancellation', 'taskgroup-batch', 'shutdown-before-cleanup']

const call = (page: Page) => page.getByRole('dialog', {name: 'Make your call'})
const kept = (page: Page) => page.getByRole('region', {name: 'Your call'})
const unwind = (page: Page) => page.locator('.unwind')
const journeyEntry = (page: Page) => page.getByRole('region', {name: 'Cancel cleanly'})
const requestsEntry = (page: Page) => page.getByRole('region', {name: 'Where credentials go'})
const REQUESTS = '/journeys/requests-credentials'
const AFTER_CANCELLATION = 'What a reader accepts'

async function shot(page: Page, name: string, fullPage = false) {
  if (!SHOTS) return
  await page.screenshot({path: `${SHOTS}/${name}.png`, fullPage, animations: 'disabled'})
}

async function noSidewaysScroll(page: Page) {
  const width = page.viewportSize()?.width ?? 0
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

async function choose(page: Page, key: string) {
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  if (!(await call(page).isVisible())) await page.getByRole('button', {name: 'Make your call'}).click()
  await expect(call(page).getByRole('button', {name: /^Submit$|^Sign in to submit$/})).toBeVisible()
  await page.keyboard.press(key)
}

async function keepWith(page: Page, key: string) {
  await choose(page, key)
  await call(page).getByRole('button', {name: 'Submit'}).click()
  await expect(page.locator('#comparison')).toBeFocused()
}

async function signInFromCall(page: Page, subject: string) {
  const chosen = await call(page).locator('.journey-direction:has(input:checked) .journey-direction-label').innerText()
  await call(page).getByRole('button', {name: 'Sign in to submit'}).click()
  await expect(page.getByRole('dialog').locator('.sign-in-answer')).toHaveText(chosen)
  await chooseInDialog(page)
  await throughProvider(page, subject)
  await skipWelcome(page)
  await expect(page.getByRole('button', {name: `Account: ${subject}@example.test`})).toBeVisible()
  await expect(call(page).getByRole('button', {name: 'Submit'})).toBeFocused()
}

async function exportedCalls(page: Page) {
  const exported = await page.request.get('/api/account/export')
  return (await exported.json()).case_attempts as Array<{case: string; direction: string; note: string | null; correct?: boolean}>
}

const unwindPanel = (page: Page) => page.getByRole('complementary', {name: 'Unwind'})
const drawingPanel = (page: Page) => page.getByRole('complementary', {name: 'Drawing'})

async function step(page: Page, name: RegExp) {
  await page.getByRole('list', {name: 'Unwind steps'}).getByRole('button', {name}).click()
}

async function forward(page: Page, times = 1) {
  for (let index = 0; index < times; index += 1) await unwind(page).getByRole('button', {name: 'What happened next'}).click()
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
  await expect(page.getByRole('link', {name: 'Cancel cleanly · 1 of 5'})).toBeVisible()
  await expect(page.getByRole('radio')).toHaveCount(0)
  await page.getByRole('button', {name: 'Make your call'}).click()
  await expect(call(page).getByRole('radio')).toHaveCount(4)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', {name: 'Show a hint'})).toHaveCount(0)
  await expect(unwind(page)).toHaveCount(0)
  await page.getByRole('tab', {name: 'Caller'}).click()
  await expect(page.getByLabel('service/handler.py')).toBeVisible()
  await page.getByRole('tab', {name: 'Change'}).click()
  await choose(page, '2')
  await call(page).getByRole('textbox', {name: 'Your condition or concern (optional)'}).fill('Only if shutdown still cancels it')
  await shot(page, 'exercise-question')
  await signInFromCall(page, person('learner'))

  await expect(call(page).getByRole('radio', {name: /Shield it, but give it an owner/})).toBeChecked()
  await expect(call(page).getByRole('textbox', {name: 'Your condition or concern (optional)'})).toHaveValue('Only if shutdown still cancels it')
  await call(page).getByRole('button', {name: 'Submit'}).click()
  await expect(page.locator('#comparison')).toBeFocused()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(kept(page)).toContainText('Shield it, but give it an owner')
  await expect(kept(page)).toContainText('“Only if shutdown still cancels it”')
  await expect(page.getByRole('heading', {level: 2, name: 'What this code does'})).toBeVisible()
  await expect(kept(page)).toContainText('Once another component holds the worker, the request no longer owns it alone')
  await expect(unwind(page).getByRole('img', {name: 'Worth keeping'})).toHaveCount(0)
  await forward(page)
  await expect(unwind(page).getByRole('img', {name: 'Worth keeping'})).toBeVisible()
  await expect(unwind(page).getByRole('img', {name: '1/5 completed'})).toBeVisible()
  await expect(unwind(page).getByRole('img', {name: '1-day streak'})).toBeVisible()
  await expect(unwind(page)).toContainText('Written for CodeCourt')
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
  await call(page).getByRole('button', {name: 'Submit'}).dblclick()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged'})).toBeVisible()
  await expect(unwind(page).getByRole('img', {name: '2/5 completed'})).toBeVisible()
  await expect(unwind(page).getByText('Adapted from a public change')).toBeHidden()
  await unwind(page).getByText('Source', {exact: true}).click()
  await expect(unwind(page).getByText('Adapted from a public change')).toBeVisible()
  await forward(page)
  const source = unwind(page).getByRole('link', {name: 'Pull request 9261', exact: true})
  await expect(source).toHaveAttribute('href', 'https://github.com/marimo-team/marimo/pull/9261')
  await expect(unwind(page).locator('.unwind-source + .unwind-quote').first()).toContainText('to ensure that this does not happen again')
  expect((await exportedCalls(page)).filter((entry) => entry.case === CASES[1])).toHaveLength(1)

  await page.reload()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged'})).toBeVisible()
  await expect(unwindPanel(page).getByRole('region', {name: 'Your call'})).toBeVisible()
  await expect(page.getByRole('button', {name: /^Your call:/})).toBeVisible()
  await expect(page.locator('.is-submitting')).toHaveCount(0)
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
  await expect(unwind(page)).toContainText('Journey complete')
  await expect(unwind(page)).not.toContainText('first time')
  await shot(page, 'exercise-finish')
  await expect(unwind(page).getByRole('button', {name: `Next: ${AFTER_CANCELLATION}`})).toBeVisible()
  await unwind(page).getByRole('link', {name: 'Journey complete'}).click()

  await expect(page).toHaveURL(new RegExp(`${JOURNEY}$`))
  await expect(page.getByRole('heading', {name: 'Journey complete.'})).toBeVisible()
  await expect(page.getByText(/correct first time/)).toHaveCount(0)
  await expect(page.getByRole('button', {name: `Next: ${AFTER_CANCELLATION}`})).toBeVisible()
  await shot(page, 'journey-complete', true)
  await page.setViewportSize({width: 375, height: 812})
  await noSidewaysScroll(page)
  await page.goto(`/cases/${CASES[4]}`)
  await forward(page)
  const following = unwind(page).getByRole('button', {name: `Next: ${AFTER_CANCELLATION}`})
  await following.scrollIntoViewIfNeeded()
  const box = await following.boundingBox()
  expect(box!.x + box!.width).toBeLessThanOrEqual(375)
  await noSidewaysScroll(page)
  await shot(page, 'mobile-finish')
  await page.setViewportSize({width: 1280, height: 860})

  const calls = await exportedCalls(page)
  expect(calls.map((entry) => entry.case)).toEqual(CASES)
  expect(calls.every((entry) => entry.correct === undefined)).toBe(true)
  await page.goto('/journeys')
  await expect(journeyEntry(page)).toContainText('Completed · Review a case')
})

test('submitting plays one brief submission, then sets the call beside what the project did, with focus on it', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 640})
  await asReviewer(page)
  await page.goto('/cases/shared-ssl-context')
  await expect(drawingPanel(page).locator('.illustration')).toBeVisible()
  await expect(page.getByRole('radio')).toHaveCount(0)
  await choose(page, '2')
  const submit = call(page).getByRole('button', {name: 'Submit'})
  await submit.click()
  await expect(submit).toHaveClass(/is-submitting/)
  await expect(page.locator('#comparison')).toBeFocused()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(kept(page)).toContainText('What the project did')
  await expect(kept(page)).toContainText('Keep the original behavior')
  await expect(kept(page)).toContainText('A maintainer drafted a version of this on 29 May 2024')
  await expect(kept(page)).not.toContainText(/match|correct|wrong/i)
  await expect(unwindPanel(page).getByRole('region', {name: 'Your call'})).toBeVisible()
  await expect(page.getByRole('list', {name: 'Unwind steps'}).getByRole('button')).toHaveCount(5)
  await noSidewaysScroll(page)
  await shot(page, 'requests-unwind')
})

const DRAWING = /^How a verify=True request reaches its TLS context/

for (const viewport of [{width: 1280, height: 860}, {width: 375, height: 812}]) {
  test(`a journey of one case leads straight to a case of the next journey at ${viewport.width}px`, async ({page}) => {
    await page.setViewportSize(viewport)
    await asReviewer(page)
    await page.goto('/cases/prometheus-12647-scraping-limit-detail-on-dropped-targets-to-save-memory')
    await keepWith(page, '1')
    const more = unwind(page).getByRole('button', {name: 'What happened next'})
    while ((await more.count()) > 0) await more.click()
    const next = unwind(page).getByRole('button', {name: 'Next: What goroutines share'})
    await expect(next).toBeVisible()
    await noSidewaysScroll(page)
    await shot(page, `finish-one-${viewport.width}`)
    await next.focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/cases\/prometheus-fresh-label-map$/)
    await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  })
}

test('the drawing reads first, then points at its line in the code', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900})
  await asReviewer(page)
  await page.goto('/cases/redirect-auth-root-uri')
  const drawing = drawingPanel(page).locator('.illustration')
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
  const before = drawingPanel(page).getByRole('figure', {name: DRAWING})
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
  expect(await page.locator('.case-body').innerText()).not.toContain('client.pem')
  expect(await before.locator('.illustration-drawing svg').evaluate((svg) => svg.outerHTML)).not.toContain('client.pem')
  await before.getByRole('button', {name: /^Show src\/requests\/adapters\.py:\d+ in the change$/}).click()
  await expect(page.locator('tr.is-flashing')).toHaveCount(1)
  await shot(page, 'illustration-before-call')

  await choose(page, '1')
  await call(page).getByRole('button', {name: 'Submit'}).click()
  await expect(page.locator('#comparison')).toBeFocused()
  await step(page, /A certificate crosses over/)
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
  await page.getByRole('tab', {name: 'Unwind'}).click()
  await forward(page, 3)
  await noSidewaysScroll(page)
  await expect(page.getByRole('tab', {name: 'Unwind'})).toHaveAttribute('aria-selected', 'true')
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
    const {journey} = (await (await page.request.get(screen.api)).json()) as {journey: {service: {parts: ServicePart[]} | null}}
    if (journey.service === null) continue
    const service = journey.service.parts
    for (const [width, height] of [[1280, 860], [375, 812]]) {
      await page.setViewportSize({width, height})
      await page.goto(screen.url)
      await serviceFits(page, service)
    }
  }
})

test('a journey from several repositories shows no service and lists its first case', async ({page}) => {
  await asReviewer(page)
  for (const {retired, current, title} of [
    {retired: 'grpc-go-connections-2', current: 'what-goroutines-share', title: 'What goroutines share'},
    {retired: 'attrs-classes', current: 'forms-a-caller-can-pass', title: 'Every form a caller can pass'},
  ]) {
    await page.goto(`/journeys/${retired}`)
    await expect(page).toHaveURL(new RegExp(`/journeys/${current}$`))
    await expect(page.getByRole('heading', {level: 1, name: title})).toBeVisible()
    await expect(page.getByRole('figure', {name: /The service/})).toHaveCount(0)
    await expect(page.getByRole('list', {name: 'Cases in this journey'}).getByRole('listitem')).toHaveCount(1)
    await noSidewaysScroll(page)
    await shot(page, `journey-${current}`)
  }
})

test('the change that queues handshakes never shows that a later case reverts it', async ({page}) => {
  await asReviewer(page)
  await page.goto('/cases/grpc-go-6884-alts-queue-alts-handshakes-once-limit-is-reached-rather-than-droppi')
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await expect(page.locator('#root')).not.toContainText(/revert/i)
})

test('the change that trims slashes never shows the later case that keeps them', async ({page}) => {
  await asReviewer(page)
  await page.goto('/cases/requests-6644-trim-excess-leading-path-separators')
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await expect(page.locator('#root')).not.toContainText(/preserve leading slashes/i)
})

test('a signature longer than any today scrolls inside the band', async ({page}) => {
  const [screen] = await journeyScreens(page)
  const long = `async def run_request(${Array.from({length: 12}, (_, index) => `argument_${index}: int`).join(', ')}) -> str:`
  let service: ServicePart[] = []
  await page.route(`**${screen.api}`, async (route) => {
    const response = await route.fetch()
    const body = (await response.json()) as {journey: {service: {parts: ServicePart[]}}}
    body.journey.service.parts[1].signature = long
    service = body.journey.service.parts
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

test('progress stays quiet and fits a phone, and the submission respects reduced motion', async ({browser}) => {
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
  await signInFromCall(page, person('phone'))
  await call(page).getByRole('button', {name: 'Submit'}).click()
  await expect(page.locator('#comparison')).toBeFocused()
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
  await expect(page.getByRole('link', {name: 'Where credentials go · 1 of 4'})).toBeVisible()
  await page.getByRole('tab', {name: 'Caller'}).click()
  await page.getByRole('tab', {name: 'Change'}).click()
  await choose(page, '1')
  await signInFromCall(page, person('credentials'))
  await call(page).getByRole('button', {name: 'Submit'}).click()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged'})).toBeVisible()
  await expect(page.getByRole('list', {name: 'Unwind steps'}).getByRole('button')).toHaveCount(4)
  await expect(kept(page)).toContainText('You carried what shipped in Requests 2.32.4 as the fix for CVE-2024-47081.')
  await kept(page).getByRole('button', {name: 'Report this case'}).click()
  const report = page.getByRole('dialog', {name: 'Report this case'})
  await expect(report.getByLabel('More than one answer holds')).toHaveCount(0)
  await report.getByLabel('It needs too much context to decide').check()
  await report.getByRole('button', {name: 'Send'}).click()
  await expect(kept(page).getByRole('button', {name: 'Edit your report on this case'})).toBeVisible()
  await forward(page)
  await expect(unwind(page).getByRole('heading', {level: 3, name: 'The lookup moves to the hostname.'})).toBeVisible()
  await expect(unwind(page).getByRole('link', {name: 'Pull request 6965', exact: true})).toHaveAttribute('href', 'https://github.com/psf/requests/pull/6965')
  await expect(unwind(page).locator('.unwind-quote')).toContainText('no one on the team had sufficient permissions')
  await expect(unwind(page).getByRole('img', {name: 'Worth keeping'})).toHaveCount(0)
  await forward(page, 2)
  await expect(unwind(page).getByRole('img', {name: 'Worth keeping'})).toBeVisible()
  await unwind(page).getByText('Source', {exact: true}).click()
  await expect(unwind(page).locator('.journey-source').getByRole('link')).toHaveAttribute('href', 'https://github.com/psf/requests/pull/6965/files')
  await shot(page, 'requests-record')

  await page.goto('/cases/redirect-auth-root-uri')
  await keepWith(page, '1')
  await expect(page.getByRole('heading', {level: 2, name: 'Merged, then fixed'})).toBeVisible()

  await page.goto('/cases/shared-ssl-context')
  await choose(page, '2')
  await call(page).getByRole('textbox', {name: 'Your condition or concern (optional)'}).fill('Only if certificates never reach it')
  await call(page).getByRole('button', {name: 'Submit'}).click()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged, then reverted'})).toBeVisible()
  await expect(kept(page)).toContainText('A maintainer drafted a version of this on 29 May 2024, and it never shipped.')
  await step(page, /A certificate crosses over/)
  await expect(unwind(page).locator('.unwind-quote')).toHaveCount(2)
  await unwind(page).getByRole('button', {name: 'Show line 17 of urllib3'}).click()
  await expect(page.getByRole('tab', {name: 'urllib3'})).toHaveAttribute('aria-selected', 'true')
  await expect(page.locator('#view-urllib3-line-17')).toHaveClass(/is-cited/)
  await step(page, /The reuse is reverted/)
  await expect(unwind(page).getByRole('img', {name: 'Worth keeping'})).toBeVisible()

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
  await signInFromCall(page, person('credentials-phone'))
  await call(page).getByRole('button', {name: 'Submit'}).click()
  await expect(page.getByRole('heading', {level: 2, name: 'Merged, then reverted'})).toBeVisible()
  await noSidewaysScroll(page)
  await shot(page, 'mobile-requests-unwind')
  await forward(page, 3)
  await unwind(page).locator('.unwind-card').scrollIntoViewIfNeeded()
  await noSidewaysScroll(page)
  await shot(page, 'mobile-requests-certificate')
  await context.close()
})
