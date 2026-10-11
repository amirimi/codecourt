import {answer, asReviewer, expect, freshContext, test} from './support'
import type {Page} from '@playwright/test'

const ITEM = 'django-message-header-parser'
const QUESTION = 'Should Django parse header parameters with the standard library?'
const OUTCOME = 'It was partly reverted before Django 6.0.'
const TRACK = 'cancel-cleanly'
const NO_NATIVE_SHARE = 'Object.defineProperty(Navigator.prototype, "share", {value: undefined, configurable: true})'

async function withoutNativeShare(page: Page) {
  await page.addInitScript(NO_NATIVE_SHARE)
}

async function answeredItem(page: Page) {
  await asReviewer(page)
  await page.goto(`/items/${ITEM}`)
  await answer(page, '2')
}

async function finishTrack(page: Page) {
  const me = await (await page.request.get('/api/me')).json()
  const headers = {'X-CSRF-Token': me.csrf_token}
  const track = await (await page.request.get(`/api/tracks/${TRACK}`)).json()
  for (const step of track.progress.steps) {
    const view = await (await page.request.get(`/api/tracks/${TRACK}/cases/${step.key}`)).json()
    const submitted = await page.request.post(`/api/tracks/${TRACK}/cases/${step.key}/attempts`, {
      headers,
      data: {attempt_id: crypto.randomUUID(), answer: view.case.answers[0].key, hint_open: false, opened_views: [], elapsed_ms: 1000},
    })
    const attempt = (await submitted.json()).attempt
    await page.request.post(`/api/tracks/${TRACK}/attempts/${attempt.id}/seen`, {headers})
  }
}

test('a challenge links to the case, tags its source and never names the answer', async ({page, browser}) => {
  await withoutNativeShare(page)
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  const outbound: string[] = []
  page.on('request', (request) => {
    if (/linkedin\.com|x\.com/.test(request.url())) outbound.push(request.url())
  })
  await answeredItem(page)

  await page.getByRole('button', {name: 'Share this case'}).click()
  const menu = page.getByRole('menu', {name: 'Share this case'})
  const linkedin = new URL((await menu.getByRole('menuitem', {name: 'Post on LinkedIn'}).getAttribute('href'))!)
  const shared = new URL(linkedin.searchParams.get('url')!)
  expect(shared.pathname).toBe(`/items/${ITEM}`)
  expect(Object.fromEntries(shared.searchParams)).toEqual({utm_source: 'linkedin', utm_medium: 'share', utm_campaign: 'challenge'})
  const x = new URL((await menu.getByRole('menuitem', {name: 'Post on X'}).getAttribute('href'))!)
  expect(x.searchParams.get('text')).toBe(`${QUESTION} I made my call on LiCode. Make yours.`)
  expect(x.searchParams.get('text')).not.toContain(OUTCOME)
  await expect(menu.getByRole('menuitem', {name: 'Post on X'})).toHaveAttribute('target', '_blank')

  await menu.getByRole('menuitem', {name: 'Copy link'}).click()
  await expect(page.getByRole('status').filter({hasText: 'Link copied'})).toBeVisible()
  const copied = new URL(await page.evaluate(() => navigator.clipboard.readText()))
  expect(copied.searchParams.get('utm_source')).toBe('copy')
  expect(outbound).toEqual([])

  const visitor = await freshContext(browser)
  const visit = await visitor.newPage()
  await visit.goto(copied.toString())
  await expect(visit.getByRole('heading', {level: 1, name: QUESTION})).toBeVisible()
  await expect(visit.getByRole('heading', {name: 'What happened'})).toHaveCount(0)
  await expect(visit.getByText(OUTCOME)).toHaveCount(0)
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
  await answeredItem(page)
  await page.getByRole('button', {name: 'Share this case'}).click()
  const shared = await page.evaluate(() => (window as unknown as {shared: ShareData}).shared)
  expect(shared.title).toBe(QUESTION)
  expect(shared.text).toBe(`${QUESTION} I made my call on LiCode. Make yours.`)
  expect(new URL(shared.url!).searchParams.get('utm_source')).toBe('native')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('a finished track is shared without the score unless the learner adds it', async ({page}) => {
  await withoutNativeShare(page)
  await asReviewer(page)
  await finishTrack(page)
  await page.goto(`/tracks/${TRACK}`)
  await expect(page.getByRole('heading', {name: 'Track complete.'})).toBeVisible()

  const share = page.getByRole('button', {name: 'Share this track'})
  await share.focus()
  await page.keyboard.press('Enter')
  const menu = page.getByRole('menu', {name: 'Share this track'})
  const plain = new URL((await menu.getByRole('menuitem', {name: 'Post on X'}).getAttribute('href'))!)
  expect(plain.searchParams.get('text')).toBe('I finished the Cancel cleanly track on LiCode, 5 cases in Python.')
  expect(new URL(plain.searchParams.get('url')!).pathname).toBe(`/tracks/${TRACK}`)
  await page.keyboard.press('Escape')

  await page.getByRole('checkbox', {name: 'Include my first-try score'}).check()
  await share.click()
  const scored = new URL((await menu.getByRole('menuitem', {name: 'Post on X'}).getAttribute('href'))!)
  expect(scored.searchParams.get('text')).toMatch(/^I finished the Cancel cleanly track on LiCode, 5 cases in Python\. \d of 5 right first time\.$/)
})

const SITE_POST = "Don't rubber-stamp AI slop. Take your review judgment back on real changes from prominent open-source projects."

test('a returning visitor shares LiCode from Home, and a first visit shows no button', async ({page}) => {
  await withoutNativeShare(page)
  await page.goto('/')
  await expect(page.getByRole('heading', {level: 1})).toBeVisible()
  await expect(page.getByRole('button', {name: 'Share LiCode'})).toHaveCount(0)

  await answeredItem(page)
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/')
  await expect(page.getByRole('heading', {name: 'Your work is where you left it.'})).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  const share = page.getByRole('button', {name: 'Share LiCode'})
  await share.focus()
  await page.keyboard.press('Enter')
  const menu = page.getByRole('menu', {name: 'Share LiCode'})
  const x = new URL((await menu.getByRole('menuitem', {name: 'Post on X'}).getAttribute('href'))!)
  expect(x.searchParams.get('text')).toBe(SITE_POST)
  const shared = new URL(x.searchParams.get('url')!)
  expect(shared.pathname).toBe('/')
  expect(Object.fromEntries(shared.searchParams)).toEqual({utm_source: 'x', utm_medium: 'share', utm_campaign: 'site'})
})

test('the account menu shares LiCode through a dialog, or the share sheet on a phone', async ({page, browser}) => {
  await withoutNativeShare(page)
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  const subject = await asReviewer(page)
  await page.getByRole('button', {name: `Account: ${subject}@example.test`}).click()
  await page.getByRole('menuitem', {name: 'Share LiCode'}).click()
  const dialog = page.getByRole('dialog', {name: 'Share LiCode'})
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
  await tab.getByRole('menuitem', {name: 'Share LiCode'}).click()
  await expect.poll(() => tab.evaluate(() => (window as unknown as {shared?: ShareData}).shared?.text)).toBe(SITE_POST)
  const sent = await tab.evaluate(() => (window as unknown as {shared: ShareData}).shared)
  expect(new URL(sent.url!).searchParams.get('utm_source')).toBe('native')
  await expect(tab.getByRole('dialog', {name: 'Share LiCode'})).toHaveCount(0)
  await phone.close()
})
