import {type Page} from '@playwright/test'
import {answer, asReviewer, expect, test} from './support'

async function carryAndAdvance(page: Page) {
  await page.getByRole('button', {name: 'Try this in your own code'}).click()
  await expect(page).toHaveURL(/\/carry(?:\?|$)/)
  await expect(page.getByText('Nothing leaves your machine. This is a grep, not an upload.')).toBeVisible()
  await page.getByRole('button', {name: 'Not now'}).click()
}

test('a session runs from case to outcome to the next change, through the carry or straight on', async ({page}) => {
  await asReviewer(page)
  await page.getByRole('button', {name: 'Review this change'}).click()

  for (let index = 0; index < 5; index += 1) {
    await expect(page).toHaveURL(/\/items\/[^/]+$/)
    await answer(page)
    if (index === 1) {
      await expect(page.getByRole('heading', {name: 'Review changes closer to home.'})).toBeVisible()
    }
    if (index % 2 === 0 && index !== 4) {
      await page.getByRole('button', {name: 'Next change'}).click()
      continue
    }
    await carryAndAdvance(page)
    await page.getByRole('button', {name: index === 4 ? 'Widen the set' : 'Next change'}).click()
  }

  await expect(page).toHaveURL('/archive')
  await expect(
    page.getByRole('heading', {name: 'Every item in this set is already in your history.'}),
  ).toBeVisible()
})

test('number keys only choose, and the outcome stays hidden until the answer is submitted', async ({page}) => {
  await asReviewer(page)
  const opened = page.waitForRequest(
    (request) => request.url().endsWith('/api/interactions') && (request.postData() ?? '').includes('case_opened'),
  )
  await page.goto('/items/kubernetes-bounded-event-workers')
  await opened
  await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
  await expect(page.getByText('Concurrency changes the observable contract')).toHaveCount(0)
  await expect(page.getByRole('heading', {name: 'Reviewer findings · 3'})).toBeVisible()

  const submissions: string[] = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().includes('/judgments')) submissions.push(request.url())
  })
  await page.keyboard.press('2')
  await expect(page.getByRole('button', {name: /^Request changes/})).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('3')
  await expect(page.getByRole('button', {name: /^Need more context/})).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', {name: /^Request changes/})).toHaveAttribute('aria-pressed', 'false')
  expect(submissions).toEqual([])
  await expect(page.getByRole('heading', {name: 'What happened'})).toHaveCount(0)

  const citation = page.getByRole('button', {name: /Cite line .* new side/}).first()
  await citation.click()
  await expect(citation).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('textbox', {name: 'Reason · optional'}).fill('The watch outlives its owner.')
  await page.getByRole('textbox', {name: 'Reason · optional'}).press('ControlOrMeta+Enter')

  await expect(page.getByRole('heading', {name: 'What happened'})).toBeVisible()
  expect(submissions).toHaveLength(1)
  await expect(page).toHaveURL(/\/items\/kubernetes-bounded-event-workers$/)
  await expect(page.getByText('Concurrency changes the observable contract')).toBeVisible()
  await expect(page.getByText('“The watch outlives its owner.”')).toBeVisible()

  await page.reload()
  await expect(page.getByText('1 line cited with your judgment.')).toBeVisible()
  await expect(page.locator('.line-number-static.is-cited')).not.toHaveCount(0)
  await expect(page.getByRole('heading', {name: 'What happened'})).toBeVisible()
})

test('the answer controls carry no manual, and ? lists the keys', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/kubernetes-bounded-event-workers')
  await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
  for (const words of ['Keys 1, 2 and 3', 'Click a line number', 'One tap, from guessing']) {
    await expect(page.getByText(words)).toHaveCount(0)
  }
  await expect(page.locator('main kbd')).toHaveCount(0)

  await page.getByRole('button', {name: 'Certain', exact: true}).hover()
  await expect(page.getByText('Certain', {exact: true})).toBeVisible()

  await page.keyboard.press('?')
  const shortcuts = page.getByRole('dialog', {name: 'Keyboard shortcuts'})
  await expect(shortcuts).toBeVisible()
  await expect(shortcuts).toContainText('Choose an answer')
  await expect(shortcuts).toContainText('Submit')
  await expect(shortcuts).toContainText('Switch between the change and its context')
  await page.keyboard.press('Escape')
  await expect(shortcuts).toHaveCount(0)
})

test('a context tab opened before submitting keeps a dot, and one opened after gets none', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/grpc-close-outside-pool-lock')
  await page.getByRole('tab', {name: 'Caller'}).click()
  await expect(page.getByRole('tab', {name: 'Caller, opened'})).toBeVisible()
  await expect(page.getByRole('tab', {name: 'Close function', exact: true})).toBeVisible()
  for (const words of ['Opening context is recorded', 'Context stays readable']) {
    await expect(page.getByText(words)).toHaveCount(0)
  }

  await answer(page)
  await page.getByRole('tab', {name: 'Close function'}).click()
  await expect(page.getByRole('tab', {name: 'Close function', exact: true})).toHaveAttribute('aria-selected', 'true')
  await page.reload()
  await expect(page.getByRole('tab', {name: 'Caller, opened'})).toBeVisible()
  await expect(page.getByRole('tab', {name: 'Close function', exact: true})).toBeVisible()
  await expect(page.getByText('Context stays readable')).toHaveCount(0)
})

test('a cited line in the rail returns to that line in the change and flashes it', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/kubernetes-bounded-event-workers')
  const citation = page.getByRole('button', {name: /Cite line .* new side/}).last()
  const label = (await citation.getAttribute('aria-label')) ?? ''
  const [, line, path] = /Cite line (\d+) on the new side of (.+)$/.exec(label) ?? []
  await citation.click()
  await page.getByRole('tab', {name: 'Caller'}).click()
  await expect(page.getByRole('tab', {name: 'Caller'})).toHaveAttribute('aria-selected', 'true')

  await page.getByRole('button', {name: `Show ${path}:${line} in the change`}).click()
  await expect(page.getByRole('tab', {name: 'Change', exact: true})).toHaveAttribute('aria-selected', 'true')
  const target = page.getByRole('button', {name: `Cite line ${line} on the new side of ${path}`})
  await expect(target).toBeInViewport()
  await expect(target).toBeFocused()
  await expect(page.locator('tr.is-flashing')).toHaveCount(1)
  await expect(page.locator('tr.is-flashing')).toHaveCount(0, {timeout: 3_000})
})

test('a reason and confidence are submitted together, and the open tab stays open after submission', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/kubernetes-bounded-event-workers')
  await page.getByRole('button', {name: 'Unbounded goroutines fixed'}).click()
  await expect(page.getByText('One goroutine per event is replaced by a queue and eight workers.')).toBeVisible()
  const context = page.getByRole('tab').nth(1)
  await context.click()
  await expect(context).toHaveAttribute('aria-selected', 'true')

  await page.getByRole('button', {name: /^Merge/}).click()
  await page
    .getByRole('textbox', {name: 'Reason · optional'})
    .fill('Bounding the goroutines removes the leak without changing what the sink sees.')
  await page.getByRole('button', {name: 'Certain'}).click()
  await page.getByRole('button', {name: /^Submit answer/}).click()

  await expect(page.getByRole('heading', {name: 'What happened'})).toBeVisible()
  await expect(page).toHaveURL(/\/items\/kubernetes-bounded-event-workers$/)
  await expect(context).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByText('Merge · Certain')).toBeVisible()
  await expect(page.getByText('Bounding the goroutines was the point of the change')).toBeVisible()
})

test('below 768px the outcome follows the submitted answer', async ({page}) => {
  await asReviewer(page)
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/items/django-message-header-parser')
  await answer(page)
  const submitted = await page.locator('.submitted-answer').boundingBox()
  const outcome = await page.locator('.outcome-panel').boundingBox()
  expect(submitted && outcome && submitted.y < outcome.y).toBe(true)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('a carry outcome persists and becomes the reason to come back', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/django-message-header-parser')
  await answer(page)
  await page.getByRole('button', {name: 'Try this in your own code'}).click()

  await expect(page.getByRole('heading', {name: /You have this pattern too/})).toBeVisible()
  await expect(page.locator('.cmd')).toBeVisible()
  await page.getByRole('button', {name: 'Yes, found something'}).click()
  await expect(page.getByRole('button', {name: 'Yes, found something'})).toHaveAttribute('aria-pressed', 'true')

  await page.reload()
  await expect(page.getByRole('button', {name: 'Yes, found something'})).toHaveAttribute('aria-pressed', 'true')

  await page.goto('/')
  await expect(page.getByText('You carried this from practice')).toBeVisible()
  await expect(page.getByText('The hot path changes the trade-off')).toBeVisible()
  await expect(page.getByText('never what you found or where')).toBeVisible()

  await page.goto('/patterns')
  await expect(page.getByRole('heading', {name: 'A mirror, not a grade.'})).toBeVisible()
  await expect(page.getByText('What you carried, and what it found')).toBeVisible()
  await expect(page.getByText('yes, found something')).toBeVisible()
})

test('a clean disagreement is shown without grading', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/grpc-close-outside-pool-lock')
  await answer(page, '2')

  await expect(page.getByText(/This merged and caused no known problems\./)).toBeVisible()
  await expect(page.locator('.outcome-panel')).not.toHaveClass(/success|danger|correct|wrong/)
  await page.getByText('More about this change').click()
  await expect(page.getByText(/The room · \d+ calls/)).toBeVisible()
})

test('a flag in the outcome reports the case, adds no words, and remembers the report', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/kubernetes-bounded-event-workers')
  await answer(page)
  const outcome = page.locator('.outcome-panel')
  const words = await outcome.innerText()

  await outcome.getByRole('button', {name: 'Report this case'}).click()
  const dialog = page.getByRole('dialog', {name: 'Report this case'})
  const send = dialog.getByRole('button', {name: 'Send'})
  await expect(send).toBeDisabled()
  await dialog.getByLabel('Something else').check()
  await expect(send).toBeDisabled()
  await dialog.getByLabel('Note').fill('The record links the wrong pull request.')
  await send.click()

  await expect(dialog).toBeHidden()
  const sent = outcome.getByRole('button', {name: 'Edit your report on this case'})
  await expect(sent).toHaveAttribute('data-sent', 'true')
  expect(await outcome.innerText()).toBe(words)
  await page.reload()
  await page.getByRole('button', {name: 'Edit your report on this case'}).click()
  await expect(dialog.getByLabel('Something else')).toBeChecked()
  await expect(dialog.getByLabel('Note')).toHaveValue('The record links the wrong pull request.')
  await dialog.getByRole('button', {name: 'Cancel'}).click()
  const exported = await (await page.request.get('/api/account/export')).json()
  expect(exported.reports).toEqual([
    expect.objectContaining({case: 'kubernetes-bounded-event-workers', reason: 'other', note: 'The record links the wrong pull request.'}),
  ])
})

test('an old outcome address opens the case with its outcome', async ({page}) => {
  await asReviewer(page)
  await page.goto('/items/django-message-header-parser')
  await answer(page)
  await page.goto('/items/django-message-header-parser/reveal')
  await expect(page).toHaveURL(/\/items\/django-message-header-parser$/)
  await expect(page.getByRole('heading', {name: 'What happened'})).toBeVisible()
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
  await page.goto('/archive?topic=observability&language=Go')
  await expect(page.getByRole('heading', {name: 'Two items match'})).toBeVisible()
  await expect(page.locator('.corpus-row')).toHaveCount(2)
  await expect(page.getByRole('button', {name: 'Topic: observability'})).toBeVisible()

  await page.getByRole('button', {name: 'Start this run'}).click()
  await expect(page).toHaveURL(/\/items\/kubernetes-bounded-event-workers\?topic=observability&language=Go$/)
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

  await page.goto('/items/kubernetes-bounded-event-workers')
  const toolBackground = await page
    .locator('[data-component="PageLayout"]')
    .evaluate((element) => getComputedStyle(element).backgroundColor)
  expect(toolBackground).toBe('rgb(255, 255, 255)')

  await page.setViewportSize({width: 375, height: 812})
  for (const path of [...publicationPaths, '/items/kubernetes-bounded-event-workers', '/investigate/tenant-profile-cache', '/nowhere']) {
    await page.goto(path)
    await expect(page.locator('.chrome')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  }
})
