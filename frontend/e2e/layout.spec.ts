import {type Page} from '@playwright/test'
import {answer, asReviewer, expect, test} from './support'

const LONG_LINES = '/items/kubernetes-bounded-event-workers'

async function chooseLayout(page: Page, layout: 'Unified' | 'Split') {
  await page.getByRole('button', {name: layout}).click()
  await expect(page.locator('.diff-view')).toHaveAttribute('data-view-type', layout.toLowerCase())
}

function width(page: Page, selector: string) {
  return page.locator(selector).first().evaluate((element) => element.getBoundingClientRect().width)
}

test('on a wide screen unified code keeps a reading width and the rail sits beside it', async ({page}) => {
  await page.setViewportSize({width: 1920, height: 1080})
  await page.goto(LONG_LINES)
  await chooseLayout(page, 'Unified')
  expect(await width(page, '.workspace-code')).toBeLessThanOrEqual(880)
  const code = await page.locator('.workspace-code').boundingBox()
  const rail = await page.locator('.workspace-rail').boundingBox()
  expect(code && rail && rail.x > code.x + code.width && Math.abs(rail.y - code.y) < 4).toBe(true)
  expect(rail && rail.width >= 320 && rail.width <= 400).toBe(true)

  const scroll = page.locator('.diff-scroll').first()
  const overflows = await scroll.evaluate((element) => element.scrollWidth > element.clientWidth)
  expect(overflows).toBe(true)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1920)
})

test('on a laptop split view shows both sides without sideways scrolling, wrapping long lines', async ({page}) => {
  await page.setViewportSize({width: 1366, height: 768})
  await page.goto(LONG_LINES)
  await chooseLayout(page, 'Split')
  const scroll = page.locator('.diff-scroll').first()
  expect(await scroll.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true)
  expect(await width(page, '.workspace-code')).toBeGreaterThan(800)
  const wrapped = page.locator('.diff-split .diff-code').filter({hasText: 'isomorphicEvent.Series.LastObservedTime'}).first()
  const box = await wrapped.boundingBox()
  expect(box && box.height > 20).toBe(true)
  await expect(page.getByRole('button', {name: /Cite line 181 on the new side/})).toBeVisible()
  await chooseLayout(page, 'Unified')
  expect(await width(page, '.workspace-code')).toBeLessThanOrEqual(880)
})

test('at 375px the code scrolls inside itself, split is not offered, and the answer follows the code', async ({page}) => {
  await page.setViewportSize({width: 375, height: 812})
  await page.goto(LONG_LINES)
  await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
  await expect(page.getByRole('button', {name: 'Split'})).toHaveCount(0)
  await expect(page.locator('.diff-view')).toHaveAttribute('data-view-type', 'unified')
  const code = await page.locator('.workspace-code').boundingBox()
  const rail = await page.locator('.workspace-rail').boundingBox()
  expect(code && rail && rail.y > code.y + code.height - 1).toBe(true)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('after submission the outcome widens the rail and keeps the tab and reading position', async ({page}) => {
  await asReviewer(page)
  await page.setViewportSize({width: 1920, height: 1080})
  await page.goto('/items/requests-root-uri-auth')
  await page.getByRole('tab', {name: 'Caller'}).click()
  await page.evaluate(() => window.scrollTo(0, 120))
  const before = await page.evaluate(() => window.scrollY)
  await answer(page)
  await expect(page.getByRole('tab', {name: 'Caller'})).toHaveAttribute('aria-selected', 'true')
  expect(Math.abs((await page.evaluate(() => window.scrollY)) - before)).toBeLessThan(40)
  const rail = await page.locator('.workspace-rail').boundingBox()
  expect(rail && rail.width > 480).toBe(true)
  await expect(page.locator('.workspace-rail .outcome-panel')).toBeVisible()
})
