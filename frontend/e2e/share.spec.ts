import {asReviewer, expect, freshContext, keepCall, test} from './support'
import type {Page} from '@playwright/test'

const CASE = 'django-message-header-parser'
const TITLE = 'Simplify header parameter parsing with the standard library'
const ECHO = 'Django merged this in March 2025 and reverted the parser six months later.'
const JOURNEY = 'cancel-cleanly'
const NO_NATIVE_SHARE = 'Object.defineProperty(Navigator.prototype, "share", {value: undefined, configurable: true})'

async function withoutNativeShare(page: Page) {
  await page.addInitScript(NO_NATIVE_SHARE)
}

async function calledCase(page: Page) {
  await asReviewer(page)
  await page.goto(`/cases/${CASE}`)
  await keepCall(page)
}

async function finishJourney(page: Page) {
  const me = await (await page.request.get('/api/me')).json()
  const headers = {'X-CSRF-Token': me.csrf_token}
  for (;;) {
    const journey = await (await page.request.get(`/api/journeys/${JOURNEY}`)).json()
    const step = journey.progress.next
    if (step === null) break
    const view = await (await page.request.get(`/api/cases/${step.key}`)).json()
    const submitted = await page.request.post(`/api/cases/${step.key}/attempts`, {
      headers,
      data: {attempt_id: crypto.randomUUID(), direction: view.case.directions[0].key, opened_views: [], elapsed_ms: 1000},
    })
    const attempt = (await submitted.json()).attempt
    await page.request.post(`/api/attempts/${attempt.id}/seen`, {headers})
  }
}

test('a challenge links to the case, tags its source and never names the answer', async ({page, browser}) => {
  await withoutNativeShare(page)
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  const outbound: string[] = []
  page.on('request', (request) => {
    if (/linkedin\.com|x\.com/.test(request.url())) outbound.push(request.url())
  })
  await calledCase(page)

  await page.getByRole('button', {name: 'Share this case'}).click()
  const menu = page.getByRole('menu', {name: 'Share this case'})
  const linkedin = new URL((await menu.getByRole('menuitem', {name: 'Post on LinkedIn'}).getAttribute('href'))!)
  const shared = new URL(linkedin.searchParams.get('url')!)
  expect(shared.pathname).toBe(`/cases/${CASE}`)
  expect(Object.fromEntries(shared.searchParams)).toEqual({utm_source: 'linkedin', utm_medium: 'share', utm_campaign: 'challenge'})
  const x = new URL((await menu.getByRole('menuitem', {name: 'Post on X'}).getAttribute('href'))!)
  expect(x.searchParams.get('text')).toBe(`${TITLE} I made my call on CodeCourt. Make yours.`)
  expect(x.searchParams.get('text')).not.toContain(ECHO)
  await expect(menu.getByRole('menuitem', {name: 'Post on X'})).toHaveAttribute('target', '_blank')

  await menu.getByRole('menuitem', {name: 'Copy link'}).click()
  await expect(page.getByRole('status').filter({hasText: 'Link copied'})).toBeVisible()
  const copied = new URL(await page.evaluate(() => navigator.clipboard.readText()))
  expect(copied.searchParams.get('utm_source')).toBe('copy')
  expect(outbound).toEqual([])

  const visitor = await freshContext(browser)
  const visit = await visitor.newPage()
  await visit.goto(copied.toString())
  await expect(visit.getByRole('heading', {level: 1, name: TITLE})).toBeVisible()
  await expect(visit.locator('.unwind')).toHaveCount(0)
  await expect(visit.getByText(ECHO)).toHaveCount(0)
  await visitor.close()
})

test('a phone hands the challenge to the system share sheet', async ({page}) => {
  await page.addInitScript(() => {
    Object.defineProperty(Navigator.prototype, 'share', {
      configurable: true,
      value: async (data: ShareData) => {
        ;(window as unknown as {shared: ShareData}).shared = data
      },
    })
  })
  await page.setViewportSize({width: 375, height: 812})
  await calledCase(page)
  await page.getByRole('button', {name: 'Share this case'}).click()
  const shared = await page.evaluate(() => (window as unknown as {shared: ShareData}).shared)
  expect(shared.title).toBe(TITLE)
  expect(shared.text).toBe(`${TITLE} I made my call on CodeCourt. Make yours.`)
  expect(new URL(shared.url!).searchParams.get('utm_source')).toBe('native')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('a finished journey is shared with no score to add', async ({page}) => {
  await withoutNativeShare(page)
  await asReviewer(page)
  await finishJourney(page)
  await page.goto(`/journeys/${JOURNEY}`)
  await expect(page.getByRole('heading', {name: 'Journey complete.'})).toBeVisible()

  const share = page.getByRole('button', {name: 'Share this journey'})
  await share.focus()
  await page.keyboard.press('Enter')
  const menu = page.getByRole('menu', {name: 'Share this journey'})
  const plain = new URL((await menu.getByRole('menuitem', {name: 'Post on X'}).getAttribute('href'))!)
  expect(plain.searchParams.get('text')).toBe('I finished the Cancel cleanly journey on CodeCourt, 5 cases in Python.')
  expect(new URL(plain.searchParams.get('url')!).pathname).toBe(`/journeys/${JOURNEY}`)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('checkbox')).toHaveCount(0)
  await expect(page.getByText(/first time|first try/)).toHaveCount(0)
})

const SITE_POST =
  "Would you merge this pull request? Review a change from Requests, Django or Kubernetes. Compare your call with the project's history."

test('a returning visitor shares CodeCourt from Home, and a first visit shows no button', async ({page}) => {
  await withoutNativeShare(page)
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1})).toBeVisible()
  await expect(page.getByRole('button', {name: 'Share CodeCourt'})).toHaveCount(0)

  await calledCase(page)
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/')
  await expect(page.getByRole('heading', {name: 'Your work is where you left it.'})).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  const share = page.getByRole('button', {name: 'Share CodeCourt'})
  await share.focus()
  await page.keyboard.press('Enter')
  const menu = page.getByRole('menu', {name: 'Share CodeCourt'})
  const x = new URL((await menu.getByRole('menuitem', {name: 'Post on X'}).getAttribute('href'))!)
  expect(x.searchParams.get('text')).toBe(SITE_POST)
  const shared = new URL(x.searchParams.get('url')!)
  expect(shared.pathname).toBe('/')
  expect(Object.fromEntries(shared.searchParams)).toEqual({utm_source: 'x', utm_medium: 'share', utm_campaign: 'site'})
})

test('the account menu shares CodeCourt through a dialog, or the share sheet on a phone', async ({page, browser}) => {
  await withoutNativeShare(page)
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  const subject = await asReviewer(page)
  await page.getByRole('button', {name: `Account: ${subject}@example.test`}).click()
  await page.getByRole('menuitem', {name: 'Share CodeCourt'}).click()
  const dialog = page.getByRole('dialog', {name: 'Share CodeCourt'})
  await expect(dialog).toContainText(SITE_POST)
  await expect(dialog.getByRole('link', {name: 'Post on X'})).toHaveAttribute('target', '_blank')
  await dialog.getByRole('button', {name: 'Copy link'}).click()
  await expect(dialog.getByRole('status')).toHaveText('Link copied')
  const copied = new URL(await page.evaluate(() => navigator.clipboard.readText()))
  expect(copied.pathname).toBe('/')
  expect(copied.searchParams.get('utm_campaign')).toBe('site')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)

  const phone = await freshContext(browser)
  const tab = await phone.newPage()
  await tab.addInitScript(() => {
    Object.defineProperty(Navigator.prototype, 'share', {
      configurable: true,
      value: async (data: ShareData) => {
        ;(window as unknown as {shared: ShareData}).shared = data
      },
    })
  })
  const other = await asReviewer(tab)
  await tab.getByRole('button', {name: `Account: ${other}@example.test`}).click()
  await tab.getByRole('menuitem', {name: 'Share CodeCourt'}).click()
  await expect.poll(() => tab.evaluate(() => (window as unknown as {shared?: ShareData}).shared?.text)).toBe(SITE_POST)
  const sent = await tab.evaluate(() => (window as unknown as {shared: ShareData}).shared)
  expect(new URL(sent.url!).searchParams.get('utm_source')).toBe('native')
  await expect(tab.getByRole('dialog', {name: 'Share CodeCourt'})).toHaveCount(0)
  await phone.close()
})
