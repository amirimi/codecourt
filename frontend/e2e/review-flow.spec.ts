import {expect, test, type Page} from '@playwright/test'

async function judgeAndSkip(page: Page) {
  await expect(page.getByRole('heading', {name: 'Your review'})).toBeVisible()
  await page.keyboard.press('1')
  await expect(page.getByRole('heading', {name: 'Judgment locked'})).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(/\/reveal(?:\?|$)/)
  await expect(page.getByText('WHAT ACTUALLY HAPPENED')).toBeVisible()
}

test('the eight-item fixture is fully traversable by keyboard', async ({page}) => {
  await page.goto('/archive')
  await expect(page.getByRole('heading', {name: '8 items match'})).toBeVisible()
  await page.getByRole('button', {name: 'Start this run'}).click()

  for (let index = 0; index < 8; index += 1) {
    await judgeAndSkip(page)
    if (index === 1) {
      await expect(page.getByRole('heading', {name: 'Review changes closer to home.'})).toBeVisible()
    }
    await page.keyboard.press('Enter')
  }

  await expect(page).toHaveURL('/archive')
  await expect(page.getByRole('heading', {name: 'Every item in this set is already in this browser’s history.'})).toBeVisible()
})

test('judgment is blind, citations persist, and the manifest resolves inline', async ({page}) => {
  await page.goto('/items/grpc-xds-cache-retention')
  await expect(page.getByRole('heading', {name: 'Your review'})).toBeVisible()
  await expect(page.getByText('WHAT ACTUALLY HAPPENED')).toHaveCount(0)
  await expect(page.getByText('REVIEW MOTIF')).toHaveCount(0)

  const citation = page.getByRole('button', {name: /Cite line .* new side/}).first()
  await citation.click()
  await expect(citation).toHaveAttribute('aria-pressed', 'true')
  await judgeAndSkip(page)

  await page.goto('/items/grpc-xds-cache-retention')
  await expect(page.getByText('1 line cited with your judgment.')).toBeVisible()
  await expect(page.locator('.line-number-static.is-cited')).not.toHaveCount(0)
  await page.goto('/items/grpc-xds-cache-retention/reveal')
  await expect(page.getByText('WHAT ACTUALLY HAPPENED')).toBeVisible()

  await page.keyboard.press('Enter')
  await judgeAndSkip(page)
  const prompt = page.locator('.manifest-prompt')
  await prompt.getByRole('textbox', {name: 'Dependency manifest'}).fill(
    'module example.test/reviewer\n\nrequire google.golang.org/grpc v1.75.0\n',
  )
  await prompt.getByRole('button', {name: 'Use this stack'}).click()
  await expect(prompt.getByText('1 of your 1 direct dependency has items here.')).toBeVisible()
  await expect(prompt.getByText('google.golang.org/grpc')).toBeVisible()
  await expect(prompt.getByRole('button', {name: 'Start a run from your stack'})).toBeVisible()
})

test('archive facets combine and survive entry into the run', async ({page}) => {
  await page.goto('/archive?topic=resource%20lifecycle&language=Go')
  await expect(page.getByRole('heading', {name: 'Two items match'})).toBeVisible()
  await expect(page.locator('.corpus-row')).toHaveCount(2)
  await expect(page.getByRole('button', {name: 'Topic: resource lifecycle'})).toBeVisible()
  await expect(page.getByRole('button', {name: 'Language: Go'})).toBeVisible()

  await page.getByRole('button', {name: 'Start this run'}).click()
  await expect(page).toHaveURL(/\/items\/grpc-xds-cache-retention\?topic=resource\+lifecycle&language=Go$/)
  await expect(page.getByText(/Scoped run · 2 items in this set/)).toBeVisible()
})

test('a clean disagreement is revealed without grading', async ({page}) => {
  await page.goto('/items/grpc-close-outside-pool-lock')
  await page.getByRole('button', {name: /Request changes/}).click()
  await page.getByRole('button', {name: /Skip both/}).click()
  await page.waitForURL(/\/reveal/)

  await expect(page).toHaveURL('/items/grpc-close-outside-pool-lock/reveal')
  await expect(page.getByText(/This merged and caused no known problems\./)).toBeVisible()
  await expect(page.getByText('WHAT ACTUALLY HAPPENED')).toBeVisible()
  await expect(page.locator('.outcome-statement')).not.toHaveClass(/success|danger|correct|wrong/)
})

test('the home page presents the corpus and leads into a judgment in one click', async ({page}) => {
  await page.goto('/')
  await expect(page.getByText('REAL CHANGES. YOUR CALL BEFORE HINDSIGHT.')).toBeVisible()
  await expect(page.getByRole('heading', {name: '8 changes, each with a verifiable commit'})).toBeVisible()
  await expect(page.locator('.corpus-row')).toHaveCount(8)
  await expect(page.getByText('REVIEW MOTIF')).toHaveCount(0)

  await page.getByRole('button', {name: 'Read the diff and decide'}).click()
  await expect(page).toHaveURL(/\/items\//)
  await expect(page.getByRole('heading', {name: 'Your review'})).toBeVisible()
})

test('the shared shell keeps publication pages aligned and never overflows on mobile', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900})
  const publicationPaths = ['/', '/archive', '/personal', '/settings']
  const leftEdges: number[] = []
  const backgrounds: string[] = []

  for (const path of publicationPaths) {
    await page.goto(path)
    const layout = page.locator('[data-component="PageLayout"]')
    const header = page.locator('[data-component="PageLayout.Header"]')
    await expect(header).toBeVisible()
    leftEdges.push(await header.evaluate((element) => element.getBoundingClientRect().left))
    backgrounds.push(await layout.evaluate((element) => getComputedStyle(element).backgroundColor))
  }

  expect(new Set(leftEdges).size).toBe(1)
  expect(new Set(backgrounds).size).toBe(1)

  await page.setViewportSize({width: 375, height: 812})
  for (const path of publicationPaths) {
    await page.goto(path)
    await expect(page.locator('.site-header')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  }
})
