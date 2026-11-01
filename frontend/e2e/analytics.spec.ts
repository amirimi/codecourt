import {answer, asReviewer, expect, test} from './support'
import type {Page} from '@playwright/test'

interface Sent {
  name?: string
  url?: string
  data?: Record<string, string>
}

/**
 * A stand-in for Umami's tracker. Like the real one, it reads its settings from its own tag, records a page view on
 * load and on every pushState, sends full addresses with the previous LiCode page as a bare-path referrer, hands every
 * payload to the page's before-send function, and sends only what comes back. Sends are kept on the window.
 */
const TRACKER = `
  const script = document.currentScript
  const scrub = window[script.dataset.beforeSend]
  window.__sent = []
  function send(payload) {
    const cleaned = scrub('event', {website: script.dataset.websiteId, hostname: location.hostname, referrer: '', ...payload})
    if (cleaned) window.__sent.push(cleaned)
  }
  let previous = ''
  function view() {
    const url = location.href
    send({url, referrer: previous})
    previous = location.pathname + location.search
  }
  const push = history.pushState
  history.pushState = function (...args) {
    const result = push.apply(history, args)
    setTimeout(view, 0)
    return result
  }
  window.umami = {track: (name, data) => send({url: location.href, name, data})}
  view()
`

async function withTracker(page: Page) {
  await page.route('**/insights/s.js', (route) => route.fulfill({contentType: 'text/javascript', body: TRACKER}))
  await page.addInitScript('Object.defineProperty(Navigator.prototype, "share", {value: undefined, configurable: true})')
}

function sent(page: Page) {
  return page.evaluate(() => (window as unknown as {__sent?: Sent[]}).__sent ?? [])
}

async function named(page: Page, name: string) {
  await expect.poll(async () => (await sent(page)).filter((entry) => entry.name === name).length).toBeGreaterThan(0)
  return (await sent(page)).filter((entry) => entry.name === name)
}

test('a visit from a share keeps only its campaign tags and records where it came from', async ({page}) => {
  await withTracker(page)
  await page.goto('/?topic=security&utm_source=x&utm_medium=share&utm_campaign=site')
  await expect.poll(async () => (await sent(page)).length).toBeGreaterThan(1)
  const [view, ...rest] = await sent(page)
  expect(view).toMatchObject({url: `${new URL(page.url()).origin}/?utm_source=x&utm_medium=share&utm_campaign=site`, website: '00000000-0000-4000-8000-000000000000'})
  expect(rest).toEqual([expect.objectContaining({name: 'visit-from-share', data: {campaign: 'site'}})])
})

test('a kept check address never reaches the tracker with its id', async ({page}) => {
  await withTracker(page)
  await page.goto('/checks/0f8e7d6c-private-id?run=3')
  await expect.poll(async () => (await sent(page))[0]?.url).toBe(`${new URL(page.url()).origin}/checks/:id`)
})

test('moving between pages records each page with the previous one as its referrer', async ({page}) => {
  await withTracker(page)
  await page.goto('/checks/0f8e7d6c-private-id?run=3')
  await page.getByRole('navigation', {name: 'Primary navigation'}).getByRole('link', {name: 'Practice'}).click()
  await expect(page).toHaveURL(/\/archive$/)
  await expect.poll(async () => (await sent(page)).filter((entry) => entry.name === undefined).length).toBe(2)
  const [, archive] = await sent(page)
  expect(archive).toMatchObject({url: `${new URL(page.url()).origin}/archive`, referrer: '/checks/:id'})
})

test('signing in, answering and sharing each record one event with only its own properties', async ({page}) => {
  await withTracker(page)
  await asReviewer(page)
  expect(await named(page, 'sign-in')).toEqual([expect.objectContaining({data: {method: 'redirect'}})])
  expect(await named(page, 'onboarding')).toEqual([
    expect.objectContaining({data: {step: 'github', action: 'skip'}}),
    expect.objectContaining({data: {step: 'topics', action: 'skip'}}),
  ])

  await page.goto('/items/django-message-header-parser')
  await answer(page, '2')
  expect(await named(page, 'answer')).toEqual([expect.objectContaining({data: {kind: 'practice'}})])

  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.getByRole('button', {name: 'Share this case'}).click()
  await page.getByRole('menuitem', {name: 'Copy link'}).click()
  expect(await named(page, 'share')).toEqual([expect.objectContaining({data: {kind: 'challenge', destination: 'copy-link'}})])
})

test('finishing a track records it once', async ({page}) => {
  await withTracker(page)
  await asReviewer(page)
  const me = await (await page.request.get('/api/me')).json()
  const headers = {'X-CSRF-Token': me.csrf_token}
  const track = await (await page.request.get('/api/tracks/cancel-cleanly')).json()
  const steps: Array<{key: string}> = track.progress.steps
  for (const step of steps.slice(0, -1)) {
    const view = await (await page.request.get(`/api/cases/${step.key}`)).json()
    const submitted = await page.request.post(`/api/cases/${step.key}/attempts`, {
      headers,
      data: {attempt_id: crypto.randomUUID(), answer: view.case.answers[0].key, hint_open: false, opened_views: [], elapsed_ms: 1000},
    })
    await page.request.post(`/api/attempts/${(await submitted.json()).attempt.id}/seen`, {headers})
  }
  await page.goto(`/cases/${steps[steps.length - 1].key}`)
  await expect(page.getByRole('button', {name: /^Submit answer/})).toBeVisible()
  await page.keyboard.press('1')
  await page.getByRole('button', {name: /^Submit answer/}).click()
  await expect(page.getByText('Track complete.')).toBeVisible()
  expect(await named(page, 'track-finished')).toEqual([expect.objectContaining({data: {track: 'cancel-cleanly'}})])
  expect(await named(page, 'answer')).toEqual([expect.objectContaining({data: {kind: 'track'}})])
})
