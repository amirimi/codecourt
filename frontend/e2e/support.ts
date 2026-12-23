import {expect, test as base, type APIRequestContext, type APIResponse, type Browser, type BrowserContext, type Locator, type Page, type Request, type Route} from '@playwright/test'

export {expect}

const GSI_SCRIPT = 'https://accounts.google.com/gsi/client'
const PROVIDER = process.env.PLAYWRIGHT_PROVIDER_URL ?? 'http://127.0.0.1:9400'
const INERT_GSI = 'window.google = {accounts: {id: {initialize() {}, prompt() {}}}}'

/** Google's script never loads in a journey. Every context gets a stand-in that prompts nothing. */
async function withoutGoogle(context: BrowserContext) {
  await context.route(GSI_SCRIPT, (route) => route.fulfill({contentType: 'text/javascript', body: INERT_GSI}))
  return context
}

export const test = base.extend({
  context: async ({context}, use) => {
    await use(await withoutGoogle(context))
  },
})

export async function freshContext(browser: Browser) {
  return withoutGoogle(await browser.newContext())
}

/**
 * A stand-in for Google's One Tap prompt that asks the controlled provider for a credential bound to the nonce the
 * page passed in, exactly as Google would, and offers to continue or dismiss.
 */
export async function offerOneTap(page: Page, subject: string) {
  const script = `
    window.google = {accounts: {id: {
      initialize(options) { window.__oneTap = options },
      prompt(listener) {
        const options = window.__oneTap
        const box = document.createElement('div')
        box.setAttribute('role', 'dialog')
        box.setAttribute('aria-label', 'Google One Tap')
        const go = document.createElement('button')
        go.textContent = 'Continue as ${subject}'
        go.onclick = async () => {
          box.remove()
          const response = await fetch('${PROVIDER}/one-tap', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({subject: '${subject}', nonce: options.nonce}),
          })
          options.callback({credential: (await response.json()).credential})
        }
        const close = document.createElement('button')
        close.textContent = 'Dismiss One Tap'
        close.onclick = () => {
          box.remove()
          listener && listener({getMomentType: () => 'dismissed', getDismissedReason: () => 'cancel_called'})
        }
        box.append(go, close)
        document.body.append(box)
      },
    }}}`
  await page.route(GSI_SCRIPT, (route) => route.fulfill({contentType: 'text/javascript', body: script}))
}

export function person(prefix: string) {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`
}

/** The controlled provider's authorization page, wherever the stack under test publishes it. */
export const PROVIDER_AUTHORIZE = new RegExp(`^${PROVIDER.replace(/[.]/g, '\\.')}/authorize`)

export async function throughProvider(page: Page, subject: string) {
  await expect(page).toHaveURL(PROVIDER_AUTHORIZE)
  await page.getByRole('textbox', {name: 'Test person'}).fill(subject)
  await page.getByRole('button', {name: 'Continue as this person'}).click()
}

/** The controlled GitHub's authorize page, as the test stack publishes it. */
export const GITHUB_AUTHORIZE = /^http:\/\/127\.0\.0\.1:9500\/login\/oauth\/authorize/

export async function throughGitHub(page: Page, login: string) {
  await expect(page).toHaveURL(GITHUB_AUTHORIZE)
  await page.getByRole('textbox', {name: 'GitHub login'}).fill(login)
  await page.getByRole('button', {name: 'Authorize CodeCourt'}).click()
}

export async function chooseInDialog(page: Page) {
  await page.getByRole('dialog').getByRole('button', {name: 'Continue with Google'}).click()
}

/**
 * A first sign-in opens the onboarding wizard. A journey about something else skips each step it shows and lands
 * where sign-in started. An account that finished the wizard before goes straight back.
 */
export async function skipWelcome(page: Page) {
  await expect(page.locator('header').getByRole('button', {name: /^Account: /})).toBeVisible()
  if (!new URL(page.url()).pathname.startsWith('/welcome')) return
  const actions = page.locator('.welcome-actions')
  if (new URL(page.url()).pathname === '/welcome/github') await actions.getByRole('button', {name: 'Skip'}).click()
  await expect(page).toHaveURL(/\/welcome\/topics/)
  await actions.getByRole('button', {name: 'Skip'}).click()
  await expect(page).not.toHaveURL(/\/welcome/)
}

export async function signIn(page: Page, subject: string) {
  await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
  await chooseInDialog(page)
  await throughProvider(page, subject)
  await skipWelcome(page)
  await expect(page.getByRole('button', {name: `Account: ${subject}@example.test`})).toBeVisible()
}

/** Wait until a dialog has finished moving into place. */
export async function settled(dialog: Locator) {
  await dialog.evaluate((element) => Promise.all(element.getAnimations({subtree: true}).map((animation) => animation.finished)))
}

/** A fresh account in this browser, for journeys that keep calls. */
export async function asReviewer(page: Page) {
  await page.goto('/')
  const subject = person('reviewer')
  await signIn(page, subject)
  return subject
}

/** Choose a direction with its number key, which opens Make your call, submit it, and wait for the comparison. */
export async function keepCall(page: Page, key = '1') {
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await page.keyboard.press(key)
  const call = page.getByRole('dialog', {name: 'Make your call'})
  await call.getByRole('button', {name: 'Submit'}).click()
  await expect(page.locator('#comparison')).toBeFocused()
}

type HoldPoint = 'request' | 'answer'

export interface Held {
  reached: Promise<void>
  deliver: () => Promise<void>
}

function signal() {
  let mark = () => {}
  const done = new Promise<void>((resolve) => {
    mark = resolve
  })
  return {done, mark}
}

function concluded(page: Page, request: Request) {
  return new Promise<void>((resolve) => {
    function end(candidate: Request) {
      if (candidate !== request) return
      page.off('requestfinished', end)
      page.off('requestfailed', end)
      resolve()
    }
    page.on('requestfinished', end)
    page.on('requestfailed', end)
  })
}

function frames(page: Page) {
  return page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
}

export async function hold(page: Page, url: RegExp | string, point: HoldPoint): Promise<Held> {
  const reached = signal()
  const released = signal()
  const settled = signal()
  let taken = false
  async function handler(route: Route) {
    if (taken) {
      await route.fallback()
      return
    }
    taken = true
    const ended = concluded(page, route.request())
    let answer: APIResponse | null = null
    if (point === 'answer') answer = await route.fetch()
    reached.mark()
    await released.done
    let delivered: Promise<void>
    if (answer === null) delivered = route.continue()
    else delivered = route.fulfill({response: answer})
    await delivered.catch(() => undefined)
    await ended
    settled.mark()
  }
  await page.route(url, handler)
  return {
    reached: reached.done,
    async deliver() {
      released.mark()
      await settled.done
      await page.unroute(url, handler)
      await frames(page)
    },
  }
}


/** History sits in the account menu once signed in, and beside the gear for a guest. */
export async function openHistory(page: Page) {
  const account = page.locator('header').getByRole('button', {name: /^Account: /})
  if ((await account.count()) > 0) {
    await account.click()
    await page.getByRole('menuitem', {name: 'History'}).click()
  } else {
    await page.locator('header').getByRole('link', {name: 'History'}).click()
  }
  await expect(page).toHaveURL(/\/history$/)
}

/** Wait until the app has taken the page over from the one the server wrote. */
export async function interactive(page: Page) {
  await expect(page.locator('.prerender')).toHaveCount(0)
}

/** Every public address, as the site lists them for crawlers. */
export async function sitemapPaths(request: APIRequestContext) {
  const sitemap = await (await request.get('/sitemap.xml')).text()
  return [...sitemap.matchAll(/<loc>[a-z]+:\/\/[^/]+([^<]*)<\/loc>/g)].map((match) => match[1])
}

export function sidewaysOverflow(page: Page) {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
}

/** How many topics the site offers someone with no GitHub: every tag its journeys carry, up to the most it lists. */
export async function offeredTopics(page: Page) {
  const {topics} = (await (await page.request.get('/api/account/topics')).json()) as {topics: Array<{group: string}>}
  return topics.filter((topic) => topic.group === 'codecourt').length
}

/** Where the header's logo sits once its drawing has arrived, and the colour of each tile. */
export async function homeLogo(page: Page) {
  const link = page.getByRole('link', {name: 'CodeCourt home'})
  const logo = link.locator('svg')
  await expect.poll(() => logo.locator('use').evaluate((use: SVGUseElement) => use.getBBox().width)).toBeGreaterThan(0)
  const shot = (await logo.screenshot()).toString('base64')
  const [front, back] = await page.evaluate(async (source) => {
    const image = new Image()
    image.src = `data:image/png;base64,${source}`
    await image.decode()
    const context = new OffscreenCanvas(image.width, image.height).getContext('2d')!
    context.drawImage(image, 0, 0)
    return [[6, 6], [17, 16]].map(([x, y]) => `rgb(${[...context.getImageData(x, y, 1, 1).data].slice(0, 3).join(', ')})`)
  }, shot)
  return {box: await logo.boundingBox(), front, back}
}
