import {type Page} from '@playwright/test'
import {asReviewer, expect, keepCall, test} from './support'

const HEADLINE = 'AI writes the code. You still answer for it.'

function specimen(page: Page) {
  return page.locator('figure.home-specimen')
}

async function noSideScroll(page: Page, width: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

async function endsWithTheJourneyBand(page: Page) {
  await expect(page.locator('.entry-card')).toHaveCount(0)
  return page.locator('.journey-entry').evaluate((band) => {
    const bottom = band.getBoundingClientRect().bottom
    return [...document.querySelectorAll('main *')].every(
      (element) => band.contains(element) || element.getBoundingClientRect().bottom <= bottom + 1,
    )
  })
}

test('a first visit states what CodeCourt is, shows a real change with its question, and one way in, all in the first screen', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 720})
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1, name: HEADLINE})).toBeInViewport()
  await expect(page.getByText('Code review practice on CodeCourt')).toBeInViewport()
  const figure = specimen(page)
  await expect(figure).toBeInViewport()
  await expect(figure.getByRole('heading', {level: 2})).toBeVisible()
  await expect(figure).toContainText(/ changed lines/)
  await expect(figure.locator('.diff-view')).toBeVisible()
  await expect(figure.getByRole('button', {name: 'Split'})).toHaveCount(0)
  await expect(page.getByRole('link', {name: 'Review this change'})).toBeInViewport()
  await expect(page.locator('main [data-component="LinkButton"][data-variant="primary"]')).toHaveCount(1)
  await expect(page.getByRole('link', {name: 'All journeys'}).first()).toBeVisible()
  await expect(page.getByRole('link', {name: 'Run checks instead'})).toHaveCount(0)
  await expect(page.getByRole('heading', {name: 'What one round gives you'})).toHaveCount(0)
  await expect(page.getByRole('button', {name: 'Go'})).toHaveCount(0)
  expect(await endsWithTheJourneyBand(page)).toBe(true)
  const text = (await page.locator('main').innerText()).toLowerCase()
  for (const word of ['difficulty', 'minutes']) {
    expect(text).not.toContain(word)
  }

  const heading = await figure.getByRole('heading', {level: 2}).innerText()
  await page.getByRole('link', {name: 'Review this change'}).click()
  await expect(page).toHaveURL(/\/cases\/[a-z-]+$/)
  await expect(page.getByRole('heading', {level: 1, name: heading})).toBeVisible()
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

test('the way in is a real link that opens the case in a new tab on a modified click', async ({page, context}) => {
  await page.goto('/')
  const way = page.getByRole('link', {name: 'Review this change'})
  const address = await way.getAttribute('href')
  expect(address).toMatch(/^\/cases\/[a-z0-9-]+$/)
  const opened = context.waitForEvent('page')
  await way.click({modifiers: ['ControlOrMeta']})
  expect(new URL((await opened).url()).pathname).toBe(address)
  await expect(page).toHaveURL('/')
  await way.focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(address!)
})

test('opening a case is not work yet, and one kept call turns Home toward the returning masthead', async ({page}) => {
  await asReviewer(page)
  await page.goto('/')
  await page.getByRole('link', {name: 'Review this change'}).click()
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  const opening = page.url()
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1, name: HEADLINE})).toBeVisible()

  await page.goto(opening)
  await keepCall(page)
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1, name: 'Your work is where you left it.'})).toBeVisible()
  await expect(page.locator('.entry-card')).toHaveCount(0)
  await expect(specimen(page)).toHaveCount(0)
})

test('at 375px the proposition and the way in come first and nothing scrolls sideways', async ({page}) => {
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/')
  const headline = page.getByRole('heading', {level: 1, name: HEADLINE})
  await expect(headline).toBeInViewport()
  const headlineBox = await headline.boundingBox()
  await expect(page.getByRole('link', {name: 'Review this change'})).toBeInViewport()
  const figureBox = await specimen(page).boundingBox()
  expect(headlineBox && figureBox && headlineBox.y < figureBox.y).toBe(true)
  await noSideScroll(page, 375)
  expect(await endsWithTheJourneyBand(page)).toBe(true)
})
