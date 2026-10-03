import {type Page} from '@playwright/test'
import {answer, asReviewer, expect, test} from './support'

const HEADLINE = 'Make the call before you know how it ended.'

function startHere(page: Page) {
  return page.locator('section.start-here')
}

async function noSideScroll(page: Page, width: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

test('a first visit states what LiCode is and recommends one case with one way in, all in the first screen', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 720})
  await page.goto('/')
  const headline = page.getByRole('heading', {level: 1, name: HEADLINE})
  await expect(headline).toBeInViewport()
  await expect(page.getByText('For engineers who approve code, including code an AI wrote')).toBeInViewport()
  const card = startHere(page)
  await expect(card).toBeInViewport()
  await expect(card).toContainText('Start here · Python')
  await expect(card.getByRole('heading', {level: 2, name: 'When should authentication survive a redirect?'})).toBeVisible()
  await expect(card).toContainText('Python · HTTP redirects · One file · 25 changed lines')
  await expect(card).toContainText('Useful background: Python and basic HTTP authentication.')
  await expect(card).toContainText('psf/requests · Requests 2.20.0')
  await expect(card.getByRole('button', {name: 'Review this change'})).toBeInViewport()
  await expect(page.locator('main [data-component="Button"][data-variant="primary"]')).toHaveCount(1)
  await expect(card.getByRole('link', {name: 'Browse all 8 changes'})).toBeVisible()
  await expect(card.getByRole('link', {name: 'Or run checks on a pending change'})).toBeVisible()
  await expect(page.getByText(/^8 real changes from grpc-go, .* and client_golang\. 3 of 8 shipped clean\.$/)).toBeVisible()
  await expect(page.getByRole('heading', {level: 2, name: 'What one round gives you'})).toBeVisible()
  const text = (await page.locator('main').innerText()).toLowerCase()
  for (const word of ['reverted', 'the boundary is wider than the function', 'difficulty', 'minutes']) {
    expect(text).not.toContain(word)
  }

  await card.getByRole('button', {name: 'Review this change'}).click()
  await expect(page).toHaveURL(/\/items\/requests-root-uri-auth$/)
  await expect(page.getByRole('heading', {level: 1, name: 'When should authentication survive a redirect?'})).toBeVisible()
  await expect(page.getByText('Original title: Strip Authorization whenever the root URI changes')).toBeVisible()
})

test('the language switch shows the Go case, and the choice is remembered on the next visit', async ({page}) => {
  await page.goto('/')
  const card = startHere(page)
  await card.getByRole('button', {name: 'Go'}).click()
  await expect(card).toContainText('Start here · Go')
  await expect(card.getByRole('heading', {level: 2, name: 'Is a fresh label map per request the right fix?'})).toBeVisible()
  await expect(card).toContainText('Go · HTTP metrics · One file · 9 changed lines')
  await page.reload()
  await expect(startHere(page)).toContainText('Start here · Go')
  await startHere(page).getByRole('button', {name: 'Review this change'}).click()
  await expect(page).toHaveURL(/\/items\/prometheus-fresh-label-map$/)
})

test('opening an item is not work yet, and one submitted answer turns Home toward unfinished work', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/grpc-xds-cache-retention')
  await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
  await page.keyboard.press('1')
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1, name: HEADLINE})).toBeVisible()

  await page.goto('/items/grpc-xds-cache-retention')
  await answer(page)
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1, name: 'Your work is where you left it.'})).toBeVisible()
  await expect(page.getByText('Pick up where you left off')).toBeVisible()
  await expect(page.getByText('Answer submitted, next step open')).toBeVisible()
  await expect(startHere(page)).toHaveCount(0)
  await expect(page.getByRole('heading', {name: 'What one round gives you'})).toHaveCount(0)
})

test('at 375px the proposition and the way in come first and nothing scrolls sideways', async ({page}) => {
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/')
  const headline = page.getByRole('heading', {level: 1, name: HEADLINE})
  await expect(headline).toBeInViewport()
  const headlineBox = await headline.boundingBox()
  const cardBox = await startHere(page).boundingBox()
  expect(headlineBox && cardBox && headlineBox.y < cardBox.y).toBe(true)
  await expect(startHere(page).getByRole('heading', {level: 2})).toBeInViewport()
  await noSideScroll(page, 375)
})
