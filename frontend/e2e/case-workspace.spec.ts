import type {Page} from '@playwright/test'
import {asReviewer, expect, keepCall, test} from './support'

const CASE = '/cases/shared-ssl-context'

const rail = (page: Page) => page.getByRole('navigation', {name: 'Case'})
const tab = (page: Page, name: string) => rail(page).getByRole('tab', {name})
const steps = (page: Page) => page.getByRole('list', {name: 'Unwind steps'}).getByRole('button')

async function firstLineTop(page: Page) {
  return page.locator('.diff-scroll tr').first().evaluate((row) => row.getBoundingClientRect().top)
}

for (const [width, height] of [[1440, 900], [1024, 768]]) {
  test(`at ${width}px the change starts near the top and nothing before the call names an outcome`, async ({page}) => {
    await page.setViewportSize({width, height})
    await page.goto(CASE)
    await expect(page.locator('.case-header').getByRole('button', {name: 'Make your call'})).toBeVisible()
    expect(await firstLineTop(page)).toBeLessThanOrEqual(280)
    await expect(steps(page)).toHaveCount(0)
    await expect(page.locator('.unwind')).toHaveCount(0)
    expect(await page.locator('.case-workspace').innerText()).not.toMatch(/reverted|Merged|Worth keeping/)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  })
}

test('the workspace keys move through the views, hide the side panels and switch the diff layout', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900})
  await page.goto(CASE)
  await expect(tab(page, 'Change')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('j')
  await expect(tab(page, 'Caller')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('k')
  await expect(tab(page, 'Change')).toHaveAttribute('aria-selected', 'true')

  await page.keyboard.press('u')
  await expect(page.locator('.diff-view')).toHaveAttribute('data-view-type', 'split')
  await page.keyboard.press('u')
  await expect(page.locator('.diff-view')).toHaveAttribute('data-view-type', 'unified')

  await page.keyboard.press('[')
  await expect(rail(page)).toHaveCount(0)
  await page.keyboard.press('[')
  await expect(rail(page)).toBeVisible()
  await page.keyboard.press(']')
  await expect(page.getByRole('complementary', {name: 'Drawing'})).toHaveCount(0)
  await page.keyboard.press(']')
  await page.keyboard.press('z')
  await expect(rail(page)).toHaveCount(0)
  await expect(page.getByRole('complementary', {name: 'Drawing'})).toHaveCount(0)
  await page.keyboard.press('z')
  await expect(rail(page)).toBeVisible()

  await page.keyboard.press('?')
  const help = page.getByRole('dialog', {name: 'Keyboard shortcuts'})
  for (const action of ['Choose a direction', 'Unified or split diff', 'Hide or show the side panels', 'Focus on the code']) {
    await expect(help).toContainText(action)
  }
})

test('after the call, J and K step through Unwind and a step brings its cited lines into view', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900})
  await asReviewer(page)
  await page.goto(CASE)
  await keepCall(page, '2')
  await expect(steps(page)).toHaveCount(5)
  await expect(steps(page).first()).toHaveAttribute('aria-current', 'step')
  await expect(page.locator('.case-header').getByRole('button', {name: /^Your call:/})).toBeVisible()
  await page.keyboard.press('j')
  await expect(steps(page).nth(1)).toHaveAttribute('aria-current', 'step')
  await expect(page.locator('.diff-gutter-selected').first()).toBeInViewport()
  await page.keyboard.press('k')
  await expect(page.getByRole('region', {name: 'Your call'})).toBeVisible()
  await page.keyboard.press('z')
  await expect(page.getByRole('complementary', {name: 'Unwind'})).toHaveCount(0)
  await page.keyboard.press('j')
  await expect(page.getByRole('complementary', {name: 'Unwind'})).toBeVisible()
  await page.keyboard.press(']')
  await steps(page).first().click()
  await expect(page.getByRole('complementary', {name: 'Unwind'})).toBeVisible()
  await page.locator('.case-header').getByRole('button', {name: /^Your call:/}).click()
  await expect(steps(page).first()).toHaveAttribute('aria-current', 'step')
})

test('a long step name shortens inside the rail and keeps its icon in view', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 800})
  await asReviewer(page)
  await page.goto(CASE)
  await keepCall(page)
  await expect(steps(page).filter({hasText: 'A certificate crosses over'})).toBeVisible()
  expect(await rail(page).evaluate((element) => element.scrollWidth - element.clientWidth)).toBe(0)
  const edge = await rail(page).evaluate((element) => element.getBoundingClientRect().right)
  for (const icon of await steps(page).locator('svg').all()) {
    const box = await icon.boundingBox()
    expect(box!.x + box!.width).toBeLessThan(edge)
  }
})
