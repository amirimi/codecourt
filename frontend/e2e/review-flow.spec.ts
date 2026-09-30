import {expect, test, type Page} from '@playwright/test'

async function judgeAndSkip(page: Page) {
  await expect(page.getByRole('heading', {name: 'Your call'})).toBeVisible()
  await page.keyboard.press('1')
  await expect(page.getByRole('heading', {name: 'Call locked'})).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(/\/reveal(?:\?|$)/)
  await expect(page.getByText('What actually happened')).toBeVisible()
}

async function carryAndAdvance(page: Page) {
  await page.getByRole('button', {name: 'Take this to your own code'}).click()
  await expect(page).toHaveURL(/\/carry(?:\?|$)/)
  await expect(page.getByText('Nothing leaves your machine. This is a grep, not an upload.')).toBeVisible()
  await page.getByRole('button', {name: 'Not now'}).click()
}

test('a session runs home to case to reveal to carry to the next item without a menu', async ({page}) => {
  await page.goto('/')
  await expect(page.getByRole('heading', {name: 'Make the call before you know how it ended.'})).toBeVisible()
  await page.getByRole('button', {name: 'Open the change'}).click()

  for (let index = 0; index < 8; index += 1) {
    await expect(page).toHaveURL(/\/items\//)
    await judgeAndSkip(page)
    if (index === 1) {
      await expect(page.getByRole('heading', {name: 'Review changes closer to home.'})).toBeVisible()
    }
    await carryAndAdvance(page)
    await page.getByRole('button', {name: index === 7 ? 'Widen the set' : 'Next change'}).click()
  }

  await expect(page).toHaveURL('/archive')
  await expect(
    page.getByRole('heading', {name: 'Every item in this set is already in your history.'}),
  ).toBeVisible()
})

test('the motif and the outcome stay hidden until the call is committed', async ({page}) => {
  await page.goto('/items/grpc-xds-cache-retention')
  await expect(page.getByRole('heading', {name: 'Your call'})).toBeVisible()
  await expect(page.getByText('What actually happened')).toHaveCount(0)
  await expect(page.getByText('Review motif')).toHaveCount(0)
  await expect(page.getByText('Follow cleanup across the ownership boundary')).toHaveCount(0)

  await expect(page.getByRole('heading', {name: 'Reviewer findings · 3'})).toBeVisible()
  await expect(page.getByText('Nothing flagged about a channel being closed')).toBeVisible()

  const citation = page.getByRole('button', {name: /Cite line .* new side/}).first()
  await citation.click()
  await expect(citation).toHaveAttribute('aria-pressed', 'true')
  await judgeAndSkip(page)

  await expect(page.getByText('Review motif')).toBeVisible()
  await page.goto('/items/grpc-xds-cache-retention')
  await expect(page.getByText('1 line cited with your judgment.')).toBeVisible()
  await expect(page.locator('.line-number-static.is-cited')).not.toHaveCount(0)
})

test('a written reason comes back as a reasoning diagnosis', async ({page}) => {
  await page.goto('/items/kubernetes-bounded-event-workers')
  await page.getByRole('button', {name: 'Unbounded goroutines fixed'}).click()
  await expect(page.getByText('One goroutine per event is replaced by a queue and eight workers.')).toBeVisible()

  await page.getByRole('button', {name: /^Merge/}).click()
  await page
    .getByRole('textbox', {name: 'What drove your call?'})
    .fill('Bounding the goroutines removes the leak without changing what the sink sees.')
  await page.getByRole('button', {name: 'Certain'}).click()
  await page.getByRole('button', {name: 'See the outcome'}).click()

  await expect(page).toHaveURL(/\/reveal$/)
  await expect(page.getByText('What you wrote before the reveal')).toBeVisible()
  await expect(page.getByText('Where that held, and where it did not')).toBeVisible()
  await expect(page.getByText('Bounding the goroutines was the point of the change')).toBeVisible()
  await expect(page.getByText('You rated yourself certain.')).toBeVisible()
})

test('a carry outcome persists and becomes the reason to come back', async ({page}) => {
  await page.goto('/items/requests-root-uri-auth')
  await judgeAndSkip(page)
  await page.getByRole('button', {name: 'Take this to your own code'}).click()

  await expect(page.getByRole('heading', {name: /You have this pattern too/})).toBeVisible()
  await expect(page.locator('.cmd')).toBeVisible()
  await page.getByRole('button', {name: 'Yes, found something'}).click()
  await expect(page.getByRole('button', {name: 'Yes, found something'})).toHaveAttribute('aria-pressed', 'true')

  await page.reload()
  await expect(page.getByRole('button', {name: 'Yes, found something'})).toHaveAttribute('aria-pressed', 'true')

  await page.goto('/')
  await expect(page.getByText('You carried this from practice')).toBeVisible()
  await expect(page.getByText('The boundary is wider than the function')).toBeVisible()
  await expect(page.getByText('never what you found or where')).toBeVisible()

  await page.goto('/patterns')
  await expect(page.getByRole('heading', {name: 'A mirror, not a grade.'})).toBeVisible()
  await expect(page.getByText('What you carried, and what it found')).toBeVisible()
  await expect(page.getByText('yes, found something')).toBeVisible()
})

test('a clean disagreement is revealed without grading', async ({page}) => {
  await page.goto('/items/grpc-close-outside-pool-lock')
  await page.getByRole('button', {name: /Request changes/}).click()
  await page.getByRole('button', {name: /Skip both/}).click()
  await page.waitForURL(/\/reveal/)

  await expect(page.getByText(/This merged and caused no known problems\./)).toBeVisible()
  await expect(page.locator('.collision')).not.toHaveClass(/success|danger|correct|wrong/)
  await expect(page.getByText('Don\'t take the reveal on trust.')).toBeVisible()
})

test('Team is announced as releasing soon, from the header and from its old address', async ({page}) => {
  await page.goto('/history')
  await page.getByRole('navigation', {name: 'Primary navigation'}).getByRole('button', {name: 'Team'}).click()
  const toast = page.getByRole('status').filter({hasText: 'Team comparisons are releasing soon.'})
  await expect(toast).toBeVisible()
  await expect(page).toHaveURL('/history')
  await toast.getByRole('button', {name: 'Dismiss'}).click()
  await expect(toast).toHaveCount(0)

  await page.goto('/team')
  await expect(page).toHaveURL('/')
  await expect(page.getByRole('status').filter({hasText: 'Team comparisons are releasing soon.'})).toBeVisible()
})

test('the archive stays filterable behind the front door', async ({page}) => {
  await page.goto('/archive?topic=resource%20lifecycle&language=Go')
  await expect(page.getByRole('heading', {name: 'Two items match'})).toBeVisible()
  await expect(page.locator('.corpus-row')).toHaveCount(2)
  await expect(page.getByRole('button', {name: 'Topic: resource lifecycle'})).toBeVisible()

  await page.getByRole('button', {name: 'Start this run'}).click()
  await expect(page).toHaveURL(/\/items\/grpc-xds-cache-retention\?topic=resource\+lifecycle&language=Go$/)
  await expect(page.getByText(/Scoped run · 2 items in this set/)).toBeVisible()
})

test('the two registers stay distinct and nothing overflows on mobile', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900})
  const publicationPaths = ['/', '/archive', '/investigate', '/history', '/patterns', '/settings']
  const backgrounds: string[] = []

  for (const path of publicationPaths) {
    await page.goto(path)
    const layout = page.locator('[data-component="PageLayout"]')
    await expect(layout).toBeVisible()
    backgrounds.push(await layout.evaluate((element) => getComputedStyle(element).backgroundColor))
  }

  expect(new Set(backgrounds).size).toBe(1)
  expect(backgrounds[0]).toBe('rgb(234, 238, 242)')

  await page.goto('/items/grpc-xds-cache-retention')
  const toolBackground = await page
    .locator('[data-component="PageLayout"]')
    .evaluate((element) => getComputedStyle(element).backgroundColor)
  expect(toolBackground).toBe('rgb(255, 255, 255)')

  await page.setViewportSize({width: 375, height: 812})
  for (const path of [...publicationPaths, '/items/grpc-xds-cache-retention', '/investigate/tenant-profile-cache', '/nowhere']) {
    await page.goto(path)
    await expect(page.locator('.chrome')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  }
})
