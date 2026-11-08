import {type Page} from '@playwright/test'
import {answer, asReviewer, expect, test} from './support'

const HEADLINE = 'Make the call before you know how it ended.'

function specimen(page: Page) {
  return page.locator('figure.home-specimen')
}

async function noSideScroll(page: Page, width: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

async function endsWithTheTrackBand(page: Page) {
  await expect(page.locator('.entry-card')).toHaveCount(0)
  return page.locator('.track-entry').evaluate((band) => {
    const bottom = band.getBoundingClientRect().bottom
    return [...document.querySelectorAll('main *')].every(
      (element) => band.contains(element) || element.getBoundingClientRect().bottom <= bottom + 1,
    )
  })
}

test('a first visit states what LiCode is, shows a real change with its question, and one way in, all in the first screen', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 720})
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1, name: HEADLINE})).toBeInViewport()
  await expect(page.getByText('For engineers who approve code, including code an AI wrote')).toBeInViewport()
  const figure = specimen(page)
  await expect(figure).toBeInViewport()
  await expect(figure.getByRole('heading', {level: 2, name: 'Should Django parse header parameters with the standard library?'})).toBeVisible()
  await expect(figure).toContainText('django/django · Python · 45 changed lines')
  await expect(figure.locator('.diff-view')).toBeVisible()
  await expect(figure.getByRole('button', {name: 'Split'})).toHaveCount(0)
  await expect(page.getByRole('button', {name: 'Review this change'})).toBeInViewport()
  await expect(page.locator('main [data-component="Button"][data-variant="primary"]')).toHaveCount(1)
  await expect(page.getByRole('link', {name: 'Browse all 5'}).first()).toBeVisible()
  await expect(page.getByRole('link', {name: 'Run checks instead'})).toBeVisible()
  await expect(page.getByRole('heading', {name: 'What one round gives you'})).toHaveCount(0)
  await expect(page.getByRole('button', {name: 'Go'})).toHaveCount(0)
  expect(await endsWithTheTrackBand(page)).toBe(true)
  const text = (await page.locator('main').innerText()).toLowerCase()
  for (const word of ['reverted', 'the hot path changes the trade-off', 'difficulty', 'minutes']) {
    expect(text).not.toContain(word)
  }

  await page.getByRole('button', {name: 'Review this change'}).click()
  await expect(page).toHaveURL(/\/items\/django-message-header-parser$/)
  await expect(page.getByRole('heading', {level: 1, name: 'Should Django parse header parameters with the standard library?'})).toBeVisible()
  await expect(page.getByText('Original title: Replace copied header parsing with email.message.Message')).toBeHidden()
  await page.getByText('Background', {exact: true}).click()
  await expect(page.getByText('Original title: Replace copied header parsing with email.message.Message')).toBeVisible()
})

test('the opening code fits without scrolling from 768px up, wrapping only lines the row cannot hold', async ({page}) => {
  const scrolls = () =>
    specimen(page).locator('.diff-scroll').evaluate((element) => element.scrollWidth > element.clientWidth)
  const tallest = () =>
    specimen(page).locator('.diff-code').evaluateAll((cells) => Math.max(...cells.map((cell) => cell.getBoundingClientRect().height)))
  for (const [width, height] of [[1920, 1080], [1366, 768], [1024, 768], [800, 900]]) {
    await page.setViewportSize({width, height})
    await page.goto('/')
    await expect(specimen(page).locator('.diff-view')).toBeVisible()
    expect(await scrolls()).toBe(false)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    if (width >= 1366) expect(await tallest()).toBeLessThanOrEqual(20)
  }
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/')
  expect(await tallest()).toBeLessThanOrEqual(20)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('a returning visitor keeps both entries side by side, under the masthead', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/kubernetes-bounded-event-workers')
  await answer(page)
  for (const [width, height] of [[1920, 1080], [1366, 768], [1100, 800]]) {
    await page.setViewportSize({width, height})
    await page.goto('/')
    await expect(page.locator('.entry-card')).toHaveCount(2)
    const masthead = await page.locator('.home-masthead').boundingBox()
    const [practice, investigate] = await Promise.all(
      [0, 1].map((index) => page.locator('.entry-card').nth(index).boundingBox()),
    )
    expect(masthead && practice && Math.abs(masthead.x - practice.x)).toBeLessThanOrEqual(1)
    expect(practice && investigate && Math.abs(practice.y - investigate.y)).toBeLessThanOrEqual(1)
  }
})

test('opening an item is not work yet, and one submitted answer turns Home toward unfinished work', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/kubernetes-bounded-event-workers')
  await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
  await page.keyboard.press('1')
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1, name: HEADLINE})).toBeVisible()

  await page.goto('/items/kubernetes-bounded-event-workers')
  await answer(page)
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1, name: 'Your work is where you left it.'})).toBeVisible()
  await expect(page.getByText('Pick up where you left off')).toBeVisible()
  await expect(page.getByText('Answer submitted, next step open')).toBeVisible()
  await expect(specimen(page)).toHaveCount(0)
  await expect(page.getByRole('heading', {name: 'What one round gives you'})).toHaveCount(0)
})

test('at 375px the proposition and the way in come first and nothing scrolls sideways', async ({page}) => {
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/')
  const headline = page.getByRole('heading', {level: 1, name: HEADLINE})
  await expect(headline).toBeInViewport()
  const headlineBox = await headline.boundingBox()
  await expect(page.getByRole('button', {name: 'Review this change'})).toBeInViewport()
  const figureBox = await specimen(page).boundingBox()
  expect(headlineBox && figureBox && headlineBox.y < figureBox.y).toBe(true)
  await noSideScroll(page, 375)
  expect(await endsWithTheTrackBand(page)).toBe(true)
})
