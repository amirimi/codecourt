import {type Page} from '@playwright/test'
import {asReviewer, expect, test} from './support'

interface TrackCasePath {
  url: string
  api: string
}

async function json<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(path)
  expect(response.ok(), path).toBe(true)
  return (await response.json()) as T
}

async function practicePaths(page: Page) {
  const archive = await json<{items: Array<{slug: string}>}>(page, '/api/archive')
  return archive.items.map((item) => item.slug)
}

async function trackCasePaths(page: Page): Promise<TrackCasePath[]> {
  const home = await json<{track: {key: string}; other_tracks: Array<{key: string}>}>(page, '/api/home')
  const paths: TrackCasePath[] = []
  for (const key of [home.track.key, ...home.other_tracks.map((other) => other.key)]) {
    const screen = await json<{progress: {steps: Array<{key: string; url: string}>}}>(page, `/api/tracks/${key}`)
    for (const step of screen.progress.steps) paths.push({url: step.url, api: `/api/cases/${step.key}`})
  }
  return paths
}

function codeWidth(page: Page) {
  return page.locator('.workspace-code').evaluate((element) => element.getBoundingClientRect().width)
}

async function railOverflow(page: Page) {
  return page.locator('.workspace-rail').evaluate((rail) => {
    const right = rail.getBoundingClientRect().right
    return [...rail.querySelectorAll('*')]
      .filter((element) => element.getClientRects().length > 0)
      .filter((element) => element.getBoundingClientRect().right > right + 1)
      .map((element) => element.className || element.tagName)
  })
}

async function cornerOnOneRow(page: Page) {
  const corner = page.locator('.workspace-rail .result-actions').first()
  return corner.evaluate((element) => {
    const rail = element.closest('.workspace-rail')!.getBoundingClientRect()
    const boxes = [...element.querySelectorAll('button, a')]
      .filter((control) => control.getClientRects().length > 0)
      .map((control) => control.getBoundingClientRect())
    const top = Math.min(...boxes.map((box) => box.top))
    return {
      count: boxes.length,
      oneRow: boxes.every((box) => Math.abs(box.top - top) <= 2),
      inside: boxes.every((box) => box.left >= rail.left - 1 && box.right <= rail.right + 1),
      targets: boxes.every((box) => box.width >= 24 && box.height >= 24),
    }
  })
}

test('every practice outcome keeps the code width and puts its secondary actions in the corner', async ({page}) => {
  test.setTimeout(120_000)
  await asReviewer(page)
  for (const slug of await practicePaths(page)) {
    await page.setViewportSize({width: 1280, height: 800})
    await page.goto(`/items/${slug}`)
    await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
    const before = await codeWidth(page)
    await page.keyboard.press('2')
    await page.getByRole('button', {name: 'Submit answer'}).click()
    await expect(page.getByRole('heading', {name: 'What happened'})).toBeVisible()
    expect(await codeWidth(page), slug).toBe(before)
    expect(await railOverflow(page), slug).toEqual([])

    const {item} = await json<{item: {provenance_label: string; outcome_link_label: string; commit_url: string; outcome_url: string}}>(
      page,
      `/api/items/${slug}/reveal`,
    )
    const corner = page.locator('.outcome-panel .result-heading')
    await expect(corner.getByRole('link', {name: item.provenance_label})).toHaveAttribute('href', item.commit_url)
    await expect(corner.getByRole('link', {name: item.outcome_link_label})).toHaveAttribute('href', item.outcome_url)
    await expect(corner.getByRole('button', {name: 'Share this case'})).toBeVisible()
    await expect(corner.getByRole('button', {name: 'Report this case'})).toBeVisible()
    await expect(page.getByRole('list', {name: 'Sources'})).toHaveCount(0)
    await expect(page.locator('#next-change')).toBeVisible()

    await page.setViewportSize({width: 375, height: 812})
    await page.reload()
    await expect(page.getByRole('heading', {name: 'What happened'})).toBeVisible()
    expect(await cornerOnOneRow(page), slug).toEqual({count: 4, oneRow: true, inside: true, targets: true})
    expect(await page.evaluate(() => document.documentElement.scrollWidth), slug).toBeLessThanOrEqual(375)
  }
})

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
  return page.locator('.track-kept .result-actions').evaluate((element) => {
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

test('every track case shows its call on the first screen and reads it back above Unwind', async ({page}) => {
  test.setTimeout(180_000)
  await asReviewer(page)
  for (const path of await trackCasePaths(page)) {
    await page.setViewportSize({width: 1280, height: 800})
    await page.goto(path.url)
    const header = page.locator('.workspace-header')
    const call = page.getByRole('region', {name: 'Make your call'})
    await expect(call.getByRole('button', {name: 'Keep my call'})).toBeInViewport()
    if ((await call.getAttribute('data-docked')) === 'true') {
      expect((await call.boundingBox())?.height ?? 0, path.url).toBeLessThanOrEqual(120)
    }
    await expect(page.locator('.workspace-rail')).toHaveCount(0)
    expect(await header.innerText(), path.url).not.toContain('?')
    expect(await header.innerText(), path.url).not.toContain('`')
    expect(await call.innerText(), path.url).not.toContain('`')

    await page.keyboard.press('1')
    if ((await call.getAttribute('data-docked')) === 'true') {
      expect((await call.boundingBox())?.height ?? 0, path.url).toBeLessThanOrEqual(180)
    }
    await page.locator('.track-code-end').scrollIntoViewIfNeeded()
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
    await expect(call, path.url).toHaveAttribute('data-docked', 'false')
    await expect(call.locator('.track-direction-detail').first()).toBeVisible()
    expect(await overflowIn(page, '.track-call'), path.url).toEqual([])
    const before = await codeWidth(page)

    await call.getByRole('button', {name: 'Keep my call'}).click()
    await expect(page.getByRole('heading', {level: 2, name: /Merged|What this code does/})).toBeVisible()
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
    const codeBox = await page.locator('.track-code').boundingBox()
    expect(keptBox && unwindBox && codeBox && keptBox.y < unwindBox.y && unwindBox.y < codeBox.y, path.url).toBe(true)
    expect(await keptCorner(page), path.url).toEqual({count: 2, oneRow: true, inside: true, targets: true})
    expect(await page.evaluate(() => document.documentElement.scrollWidth), path.url).toBeLessThanOrEqual(375)
  }
})

test('on a phone the docked call offers a way down to the directions', async ({page}) => {
  await asReviewer(page)
  const [trackCase] = await trackCasePaths(page)
  await page.setViewportSize({width: 375, height: 812})
  await page.goto(trackCase.url)
  const call = page.getByRole('region', {name: 'Make your call'})
  await expect(call).toHaveAttribute('data-docked', 'true')
  expect((await call.boundingBox())?.height ?? 0).toBeLessThanOrEqual(64)
  await call.getByRole('button', {name: 'Choose a direction'}).click()
  await expect(call).toHaveAttribute('data-docked', 'false')
  await expect(call.getByRole('radio').first()).toBeInViewport()
})

test('pressing Keep my call with no direction points to the directions', async ({page}) => {
  await asReviewer(page)
  const [trackCase] = await trackCasePaths(page)
  let posted = false
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().includes('/attempts')) posted = true
  })
  await page.goto(trackCase.url)
  const call = page.getByRole('region', {name: 'Make your call'})
  await call.getByRole('button', {name: 'Keep my call'}).click()
  await expect(call.getByRole('radio').first()).toBeFocused()
  await expect(call.getByRole('status')).toHaveText('Choose a direction first.')
  expect(posted).toBe(false)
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

test('longer titles, directions and outcomes than today still fit at both widths', async ({page}) => {
  await asReviewer(page)
  const [trackCase] = await trackCasePaths(page)
  await inflated(page, `**${trackCase.api}`, (body) => {
    const current = body.case as {
      introduction: {heading: string}
      directions: Array<{label: string; detail: string}>
    }
    current.introduction.heading = LONG_TITLE
    for (const direction of current.directions) direction.detail = `${direction.detail} It also keeps ${LONG_CODE} on every hop.`
  })
  const [slug] = await practicePaths(page)
  await inflated(page, `**/api/items/${slug}/reveal*`, (body) => {
    const item = body.item as {outcome: string; explanation: string}
    item.outcome = `${item.outcome} ${LONG_CODE} ${item.outcome}`
    item.explanation = `${item.explanation} ${LONG_CODE} ${item.explanation}`
  })

  for (const [width, height] of [[1280, 800], [375, 812]]) {
    await page.setViewportSize({width, height})
    await page.goto(trackCase.url)
    await expect(page.locator('.workspace-header')).toContainText('A later case may carry')
    expect(await overflowIn(page, '.track-call')).toEqual([])
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)

    await page.goto(`/items/${slug}`)
    await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
    if (width === 1280) {
      await page.keyboard.press('1')
      await page.getByRole('button', {name: 'Submit answer'}).click()
    }
    await expect(page.getByRole('heading', {name: 'What happened'})).toBeVisible()
    expect(await railOverflow(page)).toEqual([])
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  }
})
