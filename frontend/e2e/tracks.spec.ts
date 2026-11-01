import {asReviewer, expect, freshContext, person, test, throughProvider, chooseInDialog, skipWelcome, type Choice} from './support'
import type {Page} from '@playwright/test'

const SHOTS = process.env.LICODE_SHOTS
const TRACK = '/tracks/cancel-cleanly'
const CASES = [
  {key: 'shield-keeps-worker', correct: '1', wrong: '2'},
  {key: 'fire-and-forget-audit', correct: '2', wrong: '1'},
  {key: 'swallowed-cancellation', correct: '3', wrong: '1'},
  {key: 'taskgroup-batch', correct: '3', wrong: '1'},
  {key: 'shutdown-before-cleanup', correct: '2', wrong: '3'},
]

const rail = (page: Page) => page.getByRole('complementary', {name: 'Answer this case'})
const trackEntry = (page: Page) => page.getByRole('region', {name: 'Cancel cleanly'})
const requestsEntry = (page: Page) => page.getByRole('region', {name: 'Where credentials go'})
const REQUESTS = '/tracks/requests-credentials'

async function record(page: Page) {
  return rail(page).getByRole('region', {name: /^What happened in /})
}

async function shot(page: Page, name: string, fullPage = false) {
  if (!SHOTS) return
  await page.screenshot({path: `${SHOTS}/${name}.png`, fullPage, animations: 'disabled'})
}

async function noSidewaysScroll(page: Page) {
  const width = page.viewportSize()?.width ?? 0
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

async function choose(page: Page, key: string) {
  await expect(rail(page).getByRole('button', {name: /^Submit answer|^Sign in to submit/})).toBeVisible()
  await page.keyboard.press(key)
}

async function answerWith(page: Page, key: string) {
  await choose(page, key)
  await rail(page).getByRole('button', {name: /^Submit answer/}).click()
  await expect(rail(page).getByRole('button', {name: 'Try again'})).toBeVisible()
}

async function signInFromSubmit(page: Page, subject: string, choice: Choice) {
  const chosen = await rail(page).locator('.track-answer[aria-pressed="true"]').innerText()
  await rail(page).getByRole('button', {name: /^Sign in to submit/}).click()
  await expect(page.getByRole('dialog').locator('.sign-in-answer')).toHaveText(chosen)
  await chooseInDialog(page, choice)
  await throughProvider(page, subject)
  await skipWelcome(page)
  await expect(page.getByRole('button', {name: `Account: ${subject}@example.test`})).toBeVisible()
  await expect(rail(page).getByRole('button', {name: /^Submit answer/})).toBeFocused()
}

async function exportedAttempts(page: Page) {
  const exported = await page.request.get('/api/account/export')
  return (await exported.json()).case_attempts as Array<{case: string; number: number; correct: boolean}>
}

test('a learner starts the track, misses one, retries, leaves, returns and finishes it', async ({page}) => {
  test.setTimeout(120_000)
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/')
  await expect(requestsEntry(page)).toContainText('0/4 completed')
  await expect(requestsEntry(page)).not.toContainText('streak')
  await shot(page, 'home-new')
  await requestsEntry(page).getByRole('link', {name: 'Cancel cleanly'}).click()
  await expect(page).toHaveURL(new RegExp(`${TRACK}$`))
  await page.getByRole('button', {name: 'Start with case 1'}).click()

  await expect(page).toHaveURL(new RegExp(`/cases/${CASES[0].key}$`))
  await expect(page.getByRole('heading', {level: 1, name: 'Shield the model worker while a request waits'})).toBeVisible()
  await expect(rail(page)).toContainText('Case 1 of 5')
  await expect(rail(page)).not.toContainText('completed')
  await page.getByRole('tab', {name: 'Caller'}).click()
  await expect(page.getByLabel('service/handler.py')).toBeVisible()
  await page.getByRole('tab', {name: 'Change'}).click()
  await rail(page).getByRole('button', {name: 'Show a hint'}).click()
  await expect(rail(page).getByRole('note')).toContainText('asyncio.shield')
  await choose(page, CASES[0].wrong)
  await shot(page, 'exercise-question')
  await signInFromSubmit(page, person('learner'), 'plain')

  await expect(rail(page).getByRole('button', {name: /^Approve. Cancelling the request/})).toHaveAttribute('aria-pressed', 'true')
  await expect(rail(page).getByRole('note')).toBeVisible()
  await rail(page).getByRole('button', {name: /^Submit answer/}).click()
  await expect(rail(page).locator('.track-verdict')).toHaveText('Not quite. The shield absorbs that cancellation.')
  await expect(rail(page)).toContainText('The sound call')
  await expect(rail(page)).toContainText('1/5 completed')
  await expect(rail(page)).toContainText('1-day streak')
  await expect(rail(page)).toContainText('Written for LiCode')
  await expect(rail(page).getByRole('listitem', {name: 'Case 1, completed'})).toHaveClass(/is-arriving/)
  await shot(page, 'exercise-wrong')

  await rail(page).getByRole('button', {name: 'Show service/inference.py:7 in the change'}).first().click()
  await expect(page.locator('tr.is-flashing')).toHaveCount(1)

  await rail(page).getByRole('button', {name: 'Try again'}).click()
  await answerWith(page, CASES[0].correct)
  await expect(rail(page).locator('.track-verdict')).toHaveText('Good catch. That worker would keep running.')
  await expect(rail(page)).toContainText('1/5 completed')
  await shot(page, 'exercise-correct')

  await rail(page).getByRole('button', {name: 'Next: case 2'}).click()
  await expect(page).toHaveURL(new RegExp(`/cases/${CASES[1].key}$`))
  await choose(page, CASES[1].correct)
  await rail(page).getByRole('button', {name: /^Submit answer/}).dblclick()
  await expect(rail(page).getByRole('button', {name: 'Try again'})).toBeVisible()
  await expect(rail(page)).toContainText('2/5 completed')
  await expect(rail(page)).toContainText('Adapted from a public change')
  await expect((await record(page)).getByRole('link', {name: 'marimo-team/marimo pull request 9261'})).toHaveAttribute(
    'href',
    'https://github.com/marimo-team/marimo/pull/9261',
  )
  expect((await exportedAttempts(page)).filter((attempt) => attempt.case === CASES[1].key)).toHaveLength(1)

  await page.reload()
  await expect(rail(page).locator('.track-verdict')).toHaveText('Good catch. That entry could disappear.')
  await expect(rail(page)).toContainText('2/5 completed')
  expect(await exportedAttempts(page)).toHaveLength(3)

  await page.goto('/')
  await expect(trackEntry(page)).toContainText('2/5 completed')
  await expect(trackEntry(page)).toContainText('1-day streak')
  await expect(trackEntry(page)).toContainText('Where credentials go 0/4')
  await shot(page, 'home-returning')
  await page.reload()
  await trackEntry(page).getByRole('button', {name: 'Continue with case 3'}).click()

  for (const trackCase of CASES.slice(2)) {
    await expect(page).toHaveURL(new RegExp(`/cases/${trackCase.key}$`))
    await answerWith(page, trackCase.correct)
    const next = rail(page).getByRole('button', {name: /^Next: case/})
    if (trackCase !== CASES[CASES.length - 1]) await next.click()
  }
  await expect(rail(page)).toContainText('Track complete. 4 out of 5 correct first time.')
  await shot(page, 'exercise-finish')
  await rail(page).getByRole('button', {name: 'See the finished track'}).click()

  await expect(page).toHaveURL(new RegExp(`${TRACK}$`))
  await expect(page.getByRole('heading', {name: 'Track complete.'})).toBeVisible()
  await expect(page.getByText('4 out of 5 correct first time.')).toBeVisible()
  await expect(page.getByRole('button', {name: 'Investigate the shield case'})).toBeVisible()
  await shot(page, 'track-complete', true)

  const attempts = await exportedAttempts(page)
  expect(attempts).toHaveLength(6)
  expect(attempts.filter((attempt) => attempt.number === 1).map((attempt) => attempt.correct)).toEqual([
    false,
    true,
    true,
    true,
    true,
  ])
  await page.goto('/')
  await expect(trackEntry(page)).toContainText('Completed · 4 out of 5 correct first time')
})

interface ServicePart {
  name: string
  signature: string
}

async function trackScreens(page: Page) {
  await asReviewer(page)
  const home = await (await page.request.get('/api/home')).json()
  const keys: string[] = [home.track.key, ...home.other_tracks.map((other: {key: string}) => other.key)]
  return keys.map((key) => ({url: `/tracks/${key}`, api: `/api/tracks/${key}`}))
}

async function serviceFits(page: Page, service: ServicePart[]) {
  const figure = page.getByRole('figure', {name: /The service/})
  const lines = figure.locator('.track-service-signature')
  await expect(lines).toHaveText(service.map((part) => part.signature))
  await expect(figure.locator('.track-service-role')).toHaveCount(0)
  await noSidewaysScroll(page)
  const band = await figure.locator('.tool-band').evaluate((element) => ({
    scrolls: element.scrollWidth <= element.clientWidth || getComputedStyle(element).overflowX === 'auto',
    right: element.getBoundingClientRect().right,
    wrapped: [...element.querySelectorAll('.track-service-signature')].filter((line) => line.getClientRects().length > 1).length,
  }))
  expect(band).toEqual({scrolls: true, right: expect.any(Number), wrapped: 0})
  expect(band.right).toBeLessThanOrEqual(page.viewportSize()!.width)
}

test('every track introduces its service as one line of code per part at both widths', async ({page}) => {
  for (const screen of await trackScreens(page)) {
    const {track} = (await (await page.request.get(screen.api)).json()) as {track: {service: ServicePart[]}}
    const {service} = track
    expect(service).toHaveLength(4)
    for (const [width, height] of [[1280, 860], [375, 812]]) {
      await page.setViewportSize({width, height})
      await page.goto(screen.url)
      await serviceFits(page, service)
    }
  }
})

test('a signature longer than any today scrolls inside the band', async ({page}) => {
  const [screen] = await trackScreens(page)
  const long = `async def run_request(${Array.from({length: 12}, (_, index) => `argument_${index}: int`).join(', ')}) -> str:`
  let service: ServicePart[] = []
  await page.route(`**${screen.api}`, async (route) => {
    const response = await route.fetch()
    const body = (await response.json()) as {track: {service: ServicePart[]}}
    body.track.service[1].signature = long
    service = body.track.service
    await route.fulfill({response, json: body})
  })
  for (const [width, height] of [[1280, 860], [375, 812]]) {
    await page.setViewportSize({width, height})
    await page.goto(screen.url)
    await serviceFits(page, service)
  }
})

test('the track page names the next case and every case stays open', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto(TRACK)
  await expect(page.getByRole('heading', {level: 1, name: 'Cancel cleanly'})).toBeVisible()
  await expect(page.getByRole('figure', {name: /The service/})).toContainText('run_request')
  const cases = page.getByRole('list', {name: 'Cases in this track'}).getByRole('listitem')
  await expect(cases).toHaveCount(5)
  await expect(cases.nth(0)).toContainText('Next')
  await shot(page, 'track-new', true)
  await cases.nth(3).getByRole('link').click()
  await expect(page).toHaveURL(new RegExp(`/cases/${CASES[3].key}$`))
  await expect(page.getByRole('navigation', {name: 'Primary navigation'}).getByRole('link', {name: 'Practice'})).toHaveAttribute(
    'aria-current',
    'page',
  )
})

test('progress stays quiet and fits a phone, and motion respects the reader', async ({browser}) => {
  test.setTimeout(60_000)
  const context = await freshContext(browser)
  const page = await context.newPage()
  await page.setViewportSize({width: 375, height: 812})
  await page.emulateMedia({reducedMotion: 'reduce'})
  await page.goto('/')
  await expect(requestsEntry(page)).toContainText('0/4 completed')
  await noSidewaysScroll(page)
  await page.goto(TRACK)
  await expect(page.getByRole('button', {name: 'Start with case 1'})).toBeVisible()
  await noSidewaysScroll(page)
  await shot(page, 'mobile-track', true)
  await page.goto(`/cases/${CASES[0].key}`)
  await choose(page, CASES[0].correct)
  await signInFromSubmit(page, person('phone'), 'plain')
  await rail(page).getByRole('button', {name: /^Submit answer/}).click()
  await expect(rail(page).locator('.track-verdict')).toHaveText('Good catch. That worker would keep running.')
  await noSidewaysScroll(page)
  const animation = await rail(page).locator('.track-verdict').evaluate((element) => getComputedStyle(element).animationName)
  expect(animation).toBe('none')
  await rail(page).scrollIntoViewIfNeeded()
  await rail(page).locator('.track-result').scrollIntoViewIfNeeded()
  await shot(page, 'mobile-result')
  await page.goto('/')
  await expect(trackEntry(page)).toContainText('1/5 completed')
  await expect(trackEntry(page)).toContainText('1-day streak')
  await noSidewaysScroll(page)
  await trackEntry(page).scrollIntoViewIfNeeded()
  await shot(page, 'mobile-home')
  await context.close()
})


test('a learner works through Where credentials go and reads what happened to each change', async ({page}) => {
  test.setTimeout(120_000)
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/')
  await expect(requestsEntry(page)).toContainText('Other tracks: Cancel cleanly 0/5')
  await requestsEntry(page).getByRole('button', {name: 'Start the track'}).click()

  await expect(page).toHaveURL(new RegExp('/cases/netrc-hostname-lookup$'))
  await expect(rail(page)).toContainText('Case 1 of 4')
  await page.getByRole('tab', {name: 'Caller'}).click()
  await page.getByRole('tab', {name: 'Change'}).click()
  await choose(page, '1')
  await signInFromSubmit(page, person('credentials'), 'plain')
  await rail(page).getByRole('button', {name: /^Submit answer/}).click()
  await expect(rail(page).getByRole('button', {name: 'Try again'})).toBeVisible()
  await expect(rail(page)).toContainText('Worth keeping')
  await expect(await record(page)).toContainText('Merged')
  await expect((await record(page)).getByRole('link', {name: 'psf/requests pull request 6965'})).toHaveAttribute(
    'href',
    'https://github.com/psf/requests/pull/6965',
  )
  await expect(rail(page).locator('.track-source').getByRole('link')).toHaveAttribute(
    'href',
    'https://github.com/psf/requests/pull/6965/files',
  )
  await expect(rail(page).locator('.track-source').getByRole('link')).toHaveText('psf/requests pull request 6965 · Files changed')
  await shot(page, 'requests-record')
  await rail(page).getByRole('button', {name: 'Report this case'}).click()
  const report = page.getByRole('dialog', {name: 'Report this case'})
  await report.getByLabel('More than one answer holds').check()
  await report.getByRole('button', {name: 'Send'}).click()
  await expect(rail(page).getByRole('button', {name: 'Edit your report on this case'})).toBeVisible()

  await page.goto('/cases/redirect-auth-root-uri')
  await answerWith(page, '1')
  await expect(rail(page).locator('.track-verdict')).toHaveText('Not quite. One same-origin redirect now loses its credentials.')
  await expect(await record(page)).toContainText('Merged, then fixed')

  await page.goto('/cases/shared-ssl-context')
  await answerWith(page, '3')
  await expect(rail(page).locator('.track-verdict')).toHaveText('Good catch. That certificate would follow every later request.')
  await expect(await record(page)).toContainText('Merged, then reverted')

  await page.goto(REQUESTS)
  const cases = page.getByRole('list', {name: 'Cases in this track'}).getByRole('listitem')
  await expect(cases).toHaveCount(4)
  await expect(cases.nth(1)).toContainText('Redirects')
  await page.goto('/')
  await expect(requestsEntry(page)).toContainText('3/4 completed')
  await page.goto('/archive')
  await expect(requestsEntry(page)).toBeVisible()
  await expect(trackEntry(page)).toBeVisible()
})

test('the Requests record fits a phone', async ({browser}) => {
  test.setTimeout(60_000)
  const context = await freshContext(browser)
  const page = await context.newPage()
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/cases/shared-ssl-context')
  await noSidewaysScroll(page)
  await choose(page, '3')
  await signInFromSubmit(page, person('credentials-phone'), 'plain')
  await rail(page).getByRole('button', {name: /^Submit answer/}).click()
  await expect(await record(page)).toContainText('Merged, then reverted')
  await (await record(page)).scrollIntoViewIfNeeded()
  await noSidewaysScroll(page)
  await shot(page, 'mobile-requests-record')
  await context.close()
})
