import {type Page} from '@playwright/test'
import {asReviewer, expect, test} from './support'

interface JourneyCasePath {
  url: string
  api: string
}

async function json<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(path)
  expect(response.ok(), path).toBe(true)
  return (await response.json()) as T
}

async function journeyCasePaths(page: Page): Promise<JourneyCasePath[]> {
  const home = await json<{journey: {key: string}; other_journeys: Array<{key: string}>}>(page, '/api/home')
  const paths: JourneyCasePath[] = []
  for (const key of [home.journey.key, ...home.other_journeys.map((other) => other.key)]) {
    const screen = await json<{progress: {steps: Array<{key: string; url: string}>}}>(page, `/api/journeys/${key}`)
    for (const step of screen.progress.steps) paths.push({url: step.url, api: `/api/cases/${step.key}`})
  }
  return paths
}

function codeWidth(page: Page) {
  return page.locator('.workspace-code').evaluate((element) => element.getBoundingClientRect().width)
}

function overflowIn(page: Page, selector: string) {
  return page.locator(selector).evaluate((box) => {
    const right = box.getBoundingClientRect().right
    return [...box.querySelectorAll('*')]
      .filter((element) => element.getClientRects().length > 0)
      .filter((element) => element.getBoundingClientRect().right > right + 1)
      .map((element) => element.className || element.tagName)
  })
}

async function keptCorner(page: Page) {
  return page.locator('.journey-kept .result-actions').evaluate((element) => {
    const column = element.closest('.workspace-code')!.getBoundingClientRect()
    const boxes = [...element.querySelectorAll('button, a')]
      .filter((control) => control.getClientRects().length > 0)
      .map((control) => control.getBoundingClientRect())
    const top = Math.min(...boxes.map((box) => box.top))
    return {
      count: boxes.length,
      oneRow: boxes.every((box) => Math.abs(box.top - top) <= 2),
      inside: boxes.every((box) => box.left >= column.left - 1 && box.right <= column.right + 1),
      targets: boxes.every((box) => box.width >= 24 && box.height >= 24),
    }
  })
}

test('every journey case shows Make your call on the first screen and reads the call back above Unwind', async ({page}) => {
  test.setTimeout(180_000)
  await asReviewer(page)
  for (const path of await journeyCasePaths(page)) {
    await page.setViewportSize({width: 1280, height: 800})
    await page.goto(path.url)
    const header = page.locator('.workspace-header')
    const bar = page.getByRole('region', {name: 'Call'})
    await expect(page.getByRole('button', {name: 'Make your call'})).toBeInViewport()
    if ((await bar.getAttribute('data-docked')) === 'true') {
      expect((await bar.boundingBox())?.height ?? 0, path.url).toBeLessThanOrEqual(80)
    }
    await expect(page.getByRole('radio')).toHaveCount(0)
    await expect(page.locator('.workspace-rail')).toHaveCount(0)
    expect(await header.innerText(), path.url).not.toContain('?')
    expect(await header.innerText(), path.url).not.toContain('`')

    await page.keyboard.press('1')
    const call = page.getByRole('dialog', {name: 'Make your call'})
    await expect(call).toBeVisible()
    await expect(call.locator('.journey-direction-detail').first()).toBeVisible()
    expect(await call.innerText(), path.url).not.toContain('`')
    expect(await overflowIn(page, '.journey-popover'), path.url).toEqual([])
    const box = await call.boundingBox()
    expect(box && box.y >= 0 && box.y + box.height <= 800 && box.x + box.width <= 1280, path.url).toBe(true)
    const before = await codeWidth(page)

    await call.getByRole('button', {name: 'Submit'}).click()
    await expect(page.getByRole('heading', {level: 2, name: /Merged|Closed|What this code does/})).toBeVisible()
    expect(await codeWidth(page), path.url).toBe(before)
    expect(await overflowIn(page, '.unwind'), path.url).toEqual([])
    expect(await page.locator('.unwind').innerText(), path.url).not.toContain('`')
    const kept = page.getByRole('region', {name: 'Your call'})
    await expect(kept.getByRole('button', {name: 'Share this case'})).toBeVisible()
    await expect(kept.getByRole('button', {name: 'Report this case'})).toBeVisible()

    await page.setViewportSize({width: 375, height: 812})
    await page.reload()
    await expect(page.locator('.unwind-heading')).toBeVisible()
    const keptBox = await kept.boundingBox()
    const unwindBox = await page.locator('.unwind').boundingBox()
    const codeBox = await page.locator('.journey-code').boundingBox()
    expect(keptBox && unwindBox && codeBox && keptBox.y < unwindBox.y && unwindBox.y < codeBox.y, path.url).toBe(true)
    expect(await keptCorner(page), path.url).toEqual({count: 2, oneRow: true, inside: true, targets: true})
    expect(await page.evaluate(() => document.documentElement.scrollWidth), path.url).toBeLessThanOrEqual(375)
  }
})

test('on a phone the docked button opens the directions within the screen', async ({page}) => {
  await asReviewer(page)
  const [journeyCase] = await journeyCasePaths(page)
  await page.setViewportSize({width: 375, height: 812})
  await page.goto(journeyCase.url)
  const bar = page.getByRole('region', {name: 'Call'})
  await expect(bar).toHaveAttribute('data-docked', 'true')
  expect((await bar.boundingBox())?.height ?? 0).toBeLessThanOrEqual(64)
  await page.getByRole('button', {name: 'Make your call'}).click()
  const call = page.getByRole('dialog', {name: 'Make your call'})
  await expect(call.getByRole('radio').first()).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('pressing Submit with no direction points to the directions', async ({page}) => {
  await asReviewer(page)
  const [journeyCase] = await journeyCasePaths(page)
  let posted = false
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().includes('/attempts')) posted = true
  })
  await page.goto(journeyCase.url)
  await page.getByRole('button', {name: 'Make your call'}).click()
  const call = page.getByRole('dialog', {name: 'Make your call'})
  await call.getByRole('button', {name: 'Submit'}).click()
  await expect(call.getByRole('radio').first()).toBeFocused()
  await expect(call.getByRole('status')).toHaveText('Choose a direction first.')
  expect(posted).toBe(false)
})

test('Escape closes the popover and keeps the chosen direction', async ({page}) => {
  await asReviewer(page)
  const [journeyCase] = await journeyCasePaths(page)
  await page.goto(journeyCase.url)
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await page.keyboard.press('2')
  const call = page.getByRole('dialog', {name: 'Make your call'})
  await expect(call.getByRole('radio').nth(1)).toBeChecked()
  await page.keyboard.press('Escape')
  await expect(call).toHaveCount(0)
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeFocused()
  await page.getByRole('button', {name: 'Make your call'}).click()
  await expect(call.getByRole('radio').nth(1)).toBeChecked()
})

const LONG_CODE = '`requests.sessions.SessionRedirectMixin.rebuild_auth_for_every_redirect_hop()`'
const LONG_TITLE = `A later case may carry a much longer title naming ${LONG_CODE}`

async function inflated(page: Page, pattern: string, change: (body: Record<string, unknown>) => void) {
  await page.route(pattern, async (route) => {
    const response = await route.fetch()
    const body = (await response.json()) as Record<string, unknown>
    change(body)
    await route.fulfill({response, json: body})
  })
}

test('longer titles and directions than today still fit at both widths', async ({page}) => {
  await asReviewer(page)
  const [journeyCase] = await journeyCasePaths(page)
  await inflated(page, `**${journeyCase.api}`, (body) => {
    const current = body.case as {
      introduction: {heading: string}
      directions: Array<{label: string; detail: string}>
    }
    current.introduction.heading = LONG_TITLE
    for (const direction of current.directions) direction.detail = `${direction.detail} It also keeps ${LONG_CODE} on every hop.`
  })

  for (const [width, height] of [[1280, 800], [375, 812]]) {
    await page.setViewportSize({width, height})
    await page.goto(journeyCase.url)
    await expect(page.locator('.workspace-header')).toContainText('A later case may carry')
    await page.getByRole('button', {name: 'Make your call'}).click()
    expect(await overflowIn(page, '.journey-popover')).toEqual([])
    await page.keyboard.press('Escape')
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  }
})
