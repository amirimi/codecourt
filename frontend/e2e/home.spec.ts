import {type Page} from '@playwright/test'
import {answer, asReviewer, expect, test} from './support'

const HEADLINE = 'Make the call before you know how it ended.'

function specimen(page: Page) {
  return page.locator('figure.home-specimen')
}

async function noSideScroll(page: Page, width: number) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

test('a first visit states what LiCode is, shows a real change and one way in, all in the first screen', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 720})
  await page.goto('/')
  const headline = page.getByRole('heading', {level: 1, name: HEADLINE})
  await expect(headline).toBeInViewport()
  await expect(page.getByText('For engineers who approve code, including code an AI wrote')).toBeInViewport()
  await expect(page.getByRole('button', {name: 'Review a real change'})).toBeInViewport()
  await expect(specimen(page)).toBeInViewport()
  await expect(specimen(page)).toContainText(/next change · grpc\/grpc-go · /)
  await expect(specimen(page).locator('.diff-view')).toBeVisible()
  await expect(page.getByText(/^8 real changes from grpc-go, .* and client_golang\. 3 of 8 shipped clean\.$/)).toBeVisible()
  await expect(page.getByRole('heading', {level: 2, name: 'What one round gives you'})).toBeVisible()
  await expect(page.getByRole('heading', {level: 3})).toHaveText([
    'Your call against the record',
    'Your reasoning, read back',
    'A question for your own code',
    'Evidence you can keep',
  ])
  const text = (await page.locator('main').innerText()).toLowerCase()
  for (const word of ['reverted', 'follow cleanup across the ownership boundary']) expect(text).not.toContain(word)

  await page.getByRole('button', {name: 'Review a real change'}).click()
  await expect(page).toHaveURL(/\/items\/grpc-xds-cache-retention$/)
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
  await expect(specimen(page)).toHaveCount(0)
  await expect(page.getByRole('heading', {name: 'What one round gives you'})).toHaveCount(0)
})

test('at 375px the proposition and the way in come first and nothing scrolls sideways', async ({page}) => {
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/')
  const headline = page.getByRole('heading', {level: 1, name: HEADLINE})
  await expect(headline).toBeInViewport()
  await expect(page.getByRole('button', {name: 'Review a real change'})).toBeInViewport()
  const headlineBox = await headline.boundingBox()
  const specimenBox = await specimen(page).boundingBox()
  expect(headlineBox && specimenBox && headlineBox.y < specimenBox.y).toBe(true)
  await noSideScroll(page, 375)
})
