import type {Page} from '@playwright/test'
import {expect, hold, homeLogo, sidewaysOverflow, test} from './support'

const CASE = '/cases/netrc-hostname-lookup'
const OTHER_CASE = '/cases/prometheus-fresh-label-map'
const LESSON = 'Pick credentials by the host the connection actually goes to, never by text cut from the URL.'
const TEMPLATES = ['/', '/journeys', '/journeys/requests-credentials', '/about', '/python-code-review', '/how-to-practice-code-review', CASE, OTHER_CASE]
const LOGO = {
  light: {front: 'rgb(42, 31, 36)', back: 'rgb(79, 70, 229)'},
  dark: {front: 'rgb(231, 233, 243)', back: 'rgb(139, 147, 255)'},
}
const nav = (page: Page) => page.getByRole('navigation', {name: 'Primary navigation'})

/** One heading, a way home and to the catalog, no outcome and no sideways scroll, for eyes and for a screen reader. */
async function readable(page: Page) {
  await expect(page.locator('h1:visible')).toHaveCount(1)
  await expect(page.getByRole('heading', {level: 1})).toHaveCount(1)
  await expect(page.getByRole('link', {name: 'CodeCourt home'})).toBeVisible()
  await expect(nav(page).getByRole('link', {name: 'Journeys'})).toBeVisible()
  await expect(page.locator('.gated:visible')).toHaveCount(0)
  expect(await page.locator('body').ariaSnapshot()).not.toContain(LESSON)
  expect(await page.locator('body').innerText()).not.toContain(LESSON)
  expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0)
}

for (const width of [375, 1280]) {
  for (const colorScheme of ['light', 'dark'] as const) {
    test(`every kind of page reads without scripts at ${width}px in ${colorScheme}`, async ({browser}) => {
      const context = await browser.newContext({javaScriptEnabled: false, viewport: {width, height: 812}, colorScheme})
      const page = await context.newPage()
      for (const path of TEMPLATES) {
        await page.goto(path)
        await readable(page)
      }
      await context.close()
    })
  }
}

for (const width of [1280, 375, 320]) {
  for (const colorScheme of ['light', 'dark'] as const) {
    test(`the logo looks the same before and after the app starts at ${width}px in ${colorScheme}`, async ({page}) => {
      await page.setViewportSize({width, height: 812})
      await page.emulateMedia({colorScheme})
      const me = await hold(page, '**/api/me', 'request')
      await page.goto(CASE)
      await me.reached
      const before = await homeLogo(page)
      expect(before).toMatchObject(LOGO[colorScheme])
      expect(before.box).toMatchObject({width: 135, height: 20})
      expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0)
      await me.deliver()
      await expect(page.locator('.prerender')).toHaveCount(0)
      const after = await homeLogo(page)
      expect(after).toMatchObject(LOGO[colorScheme])
      expect(after.box).toMatchObject({width: 135, height: 20, x: before.box!.x})
      expect(await sidewaysOverflow(page)).toBeLessThanOrEqual(0)
    })
  }
}

test('a bundle that never arrives leaves the page readable and its links working', async ({page}) => {
  await page.route('**/assets/*.js', (route) => route.abort())
  for (const path of TEMPLATES) {
    await page.goto(path)
    await readable(page)
  }
  await nav(page).getByRole('link', {name: 'Journeys'}).click()
  await expect(page).toHaveURL('/journeys')
  await expect(page.getByRole('heading', {level: 1, name: 'Code review exercises'})).toBeVisible()
})

for (const [failing, address] of [['session', '**/api/me'], ['content', `**/api${CASE}`]]) {
  test(`a failed ${failing} request keeps the public page, says so and recovers`, async ({page}) => {
    await page.setViewportSize({width: 375, height: 812})
    await page.route(address, (route) => route.fulfill({status: 503, contentType: 'application/json', body: '{}'}))
    await page.goto(CASE)
    const alert = page.getByRole('alert')
    await expect(alert).toBeInViewport()
    await readable(page)
    await expect(page.locator('main:visible')).toContainText('Requests reads .netrc for the host a request goes to.')
    await page.unroute(address)
    await alert.getByRole('button', {name: 'Try again'}).click()
    await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
    await expect(page.locator('.prerender')).toHaveCount(0)
    await expect(page.getByRole('alert')).toHaveCount(0)
  })
}

test('a private page whose session fails shows no public page in its place', async ({page}) => {
  await page.route('**/api/me', (route) => route.fulfill({status: 503, contentType: 'application/json', body: '{}'}))
  await page.goto('/history')
  await expect(page.getByRole('heading', {level: 1, name: 'That view could not be loaded.'})).toBeVisible()
  await expect(page.locator('.prerender, .gated')).toHaveCount(0)
})

test('the page stays readable while the app starts, then gives way once to the same page', async ({page}) => {
  const me = await hold(page, '**/api/me', 'request')
  await page.goto(CASE)
  await me.reached
  await readable(page)
  await page.locator('.prerender').getByRole('link', {name: 'CodeCourt home'}).focus()
  await me.deliver()
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await expect(page.locator('.prerender')).toHaveCount(0)
  await expect(page.getByRole('heading', {level: 1})).toHaveCount(1)
})

/** What the document declares about its address, and the outcome it carries for search. */
function declared(page: Page) {
  return page.evaluate(() => {
    const owned =
      'meta[name="description"], meta[name="robots"], meta[property^="og:"], meta[name^="twitter:"], link[rel="canonical"], link[rel="alternate"], script[type="application/ld+json"]'
    const tags = [...document.head.querySelectorAll(owned)].map((element) => element.outerHTML).sort()
    return {title: document.title, tags, gated: [...document.querySelectorAll('.gated')].map((element) => element.textContent)}
  })
}

async function fresh(page: Page, path: string) {
  const other = await page.context().newPage()
  await other.goto(path)
  await expect(other.locator('.prerender')).toHaveCount(0)
  await expect(other.locator('#root h1')).toBeVisible()
  const found = await declared(other)
  await other.close()
  return found
}

async function matchesAFreshVisit(page: Page, path: string) {
  await expect(page).toHaveURL(path)
  const expected = await fresh(page, path)
  await expect.poll(() => declared(page)).toEqual(expected)
}

test('moving between public pages and back declares what a direct visit would', async ({page}) => {
  await page.goto('/about')
  await page.getByRole('navigation', {name: 'Footer'}).getByRole('link', {name: 'Contact us'}).click()
  await matchesAFreshVisit(page, '/contact')
  await page.goBack()
  await matchesAFreshVisit(page, '/about')
})

test('a private page keeps nothing of the public one, and coming back leaves no noindex', async ({page}) => {
  await page.goto(CASE)
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await page.locator('header').getByRole('link', {name: 'History'}).click()
  await expect(page).toHaveURL('/history')
  await expect(page.locator('.gated')).toHaveCount(0)
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', 'noindex')
  await expect(page.locator('link[rel="canonical"], meta[property="og:url"], script[type="application/ld+json"]')).toHaveCount(0)
  await page.goBack()
  await matchesAFreshVisit(page, CASE)
  await expect(page.locator('meta[name="robots"][content="noindex"]')).toHaveCount(0)
})

test('a second case carries only its own outcome', async ({page}) => {
  await page.goto('/journeys')
  await page.locator(`main a[href="${CASE}"]`).click()
  await matchesAFreshVisit(page, CASE)
  await page.goBack()
  await page.locator(`main a[href="${OTHER_CASE}"]`).click()
  await matchesAFreshVisit(page, OTHER_CASE)
  await expect(page.locator('.gated')).toHaveCount(1)
  await expect(page.locator('.gated')).toBeHidden()
  expect(await page.locator('.gated').textContent()).not.toContain(LESSON)
})

test('a slow answer for a page already left changes nothing', async ({page}) => {
  await page.goto('/')
  await expect(page.locator('#root h1')).toBeVisible()
  const slow = await hold(page, /\/journeys$/, 'answer')
  await nav(page).getByRole('link', {name: 'Journeys'}).click()
  await slow.reached
  await expect(page.locator('link[rel="canonical"]')).toHaveCount(0)
  await page.goBack()
  await slow.deliver()
  await matchesAFreshVisit(page, '/')
})

test('an address with an anchor opens at its section', async ({page}) => {
  await page.goto('/how-to-practice-code-review#exercise')
  await expect(page.locator('.prerender')).toHaveCount(0)
  await expect(page.locator('#exercise')).toHaveCount(1)
  await expect(page.locator('#exercise').getByRole('heading')).toBeInViewport()
})
