import {asReviewer, expect, keepCall, test} from './support'

const CASE = '/cases/netrc-hostname-lookup'
const LESSON = 'Pick credentials by the host the connection actually goes to, never by text cut from the URL.'
const OUTCOME = 'The leak gets a CVE.'

function firstTitle(html: string) {
  const found = /<title>([^<]*)<\/title>/.exec(html)
  if (found === null) throw new Error('The page has no title.')
  return found[1].replaceAll('&#x27;', "'").replaceAll('&amp;', '&')
}

for (const viewport of [{width: 1280, height: 800}, {width: 375, height: 800}]) {
  for (const colorScheme of ['light', 'dark'] as const) {
    test(`a guest at ${viewport.width}px in ${colorScheme} neither sees nor hears the outcome the page carries`, async ({page, request}) => {
      const html = await (await request.get(CASE)).text()
      expect(html).toContain(LESSON)
      await page.setViewportSize(viewport)
      await page.emulateMedia({colorScheme})
      await page.goto(CASE)
      await expect(page.getByRole('heading', {level: 1})).toHaveText('Only use hostname to do netrc lookup instead of netloc')
      await expect(page.locator('.gated')).toHaveCount(1)
      await expect(page.locator('.gated')).toBeHidden()
      const heard = await page.locator('body').ariaSnapshot()
      expect(heard).not.toContain(LESSON)
      expect(heard).not.toContain(OUTCOME)
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
      expect(overflow).toBeLessThanOrEqual(0)
    })
  }
}

test('a guest who submits is asked to sign in, and the outcome stays hidden', async ({page}) => {
  await page.goto(CASE)
  await expect(page.getByRole('heading', {level: 1})).toBeVisible()
  await page.keyboard.press('1')
  await page.keyboard.press('Control+Enter')
  await expect(page.getByRole('dialog')).toBeVisible()
  await expect(page.locator('.gated')).toBeHidden()
})

test('a signed-in call shows the outcome the page was carrying', async ({page}) => {
  await asReviewer(page)
  await page.goto(CASE)
  await keepCall(page)
  await page.getByRole('button', {name: 'What happened next'}).click()
  await expect(page.getByRole('heading', {name: 'The lookup moves to the hostname.'})).toBeVisible()
  await page.getByRole('button', {name: 'What happened next'}).click()
  await expect(page.getByRole('heading', {name: OUTCOME})).toBeVisible()
})

test('the server and the app give every page the same title and the same heading', async ({page, request}) => {
  const sitemap = await (await request.get('/sitemap.xml')).text()
  const paths = [...sitemap.matchAll(/<loc>[a-z]+:\/\/[^/]+([^<]*)<\/loc>/g)].map((match) => match[1])
  expect(paths).toHaveLength(31)
  for (const path of paths) {
    const html = await (await request.get(path)).text()
    const heading = /<h1>([^<]*)<\/h1>/.exec(html)
    await page.goto(path)
    const shown = page.locator('#root h1')
    await expect(shown).toHaveCount(1)
    await expect(shown).toBeVisible()
    expect(await page.title()).toBe(firstTitle(html))
    expect(heading?.[1].trim().replaceAll('&#39;', "'")).toBe((await shown.textContent())?.trim())
  }
})

test('without scripts a page shows its change and not its outcome', async ({browser}) => {
  const context = await browser.newContext({javaScriptEnabled: false})
  const page = await context.newPage()
  await page.goto(CASE)
  await expect(page.getByRole('heading', {level: 1})).toBeVisible()
  await expect(page.locator('.gated')).toBeHidden()
  await context.close()
})

test('About is one link from Home and reaches every case', async ({page}) => {
  await page.goto('/')
  await page.getByRole('navigation', {name: 'Footer'}).getByRole('link', {name: 'About us'}).click()
  await expect(page.getByRole('heading', {level: 1, name: 'About LiCode'})).toBeVisible()
  await expect(page.locator('a[href^="/cases/"]')).toHaveCount(16)
})
