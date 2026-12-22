import {asReviewer, chooseInDialog, expect, interactive, person, test, throughProvider} from './support'

const WITH_FOOTER = [
  '/',
  '/journeys',
  '/journeys/requests-credentials',
  '/about',
  '/contact',
  '/privacy',
  '/terms',
  '/how-to-practice-code-review',
  '/history',
  '/settings',
  '/settings/topics',
  '/settings/data',
  '/no-such-page',
]
const WITHOUT_FOOTER = ['/cases/netrc-hostname-lookup']
const PAGES = [
  {link: 'About us', path: '/about', heading: 'About CodeCourt'},
  {link: 'Contact us', path: '/contact', heading: 'Contact us'},
  {link: 'Privacy', path: '/privacy', heading: 'Privacy'},
  {link: 'Terms', path: '/terms', heading: 'Terms'},
]

for (const viewport of [{width: 1280, height: 800}, {width: 375, height: 800}]) {
  for (const colorScheme of ['light', 'dark'] as const) {
    test(`the footer fits and can be pressed at ${viewport.width}px in ${colorScheme}`, async ({page}) => {
      await page.setViewportSize(viewport)
      await page.emulateMedia({colorScheme})
      for (const path of WITH_FOOTER) {
        await page.goto(path)
        await interactive(page)
        const footer = page.getByRole('navigation', {name: 'Footer'})
        await expect(footer).toHaveCount(1)
        await footer.scrollIntoViewIfNeeded()
        const links = footer.getByRole('link')
        await expect(links).toHaveCount(6)
        let smallest = 24
        if (viewport.width < 768) smallest = 44
        for (const link of await links.all()) {
          const box = await link.boundingBox()
          expect(box?.height).toBeGreaterThanOrEqual(smallest)
        }
        const bottom = await page.locator('.site-footer').evaluate((element) => element.getBoundingClientRect().bottom + window.scrollY)
        const pageHeight = await page.evaluate(() => document.documentElement.scrollHeight)
        expect(Math.abs(pageHeight - bottom)).toBeLessThanOrEqual(1)
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
        expect(overflow).toBeLessThanOrEqual(0)
      }
    })
  }
}

test('each internal footer link opens its page without a reload', async ({page}) => {
  await page.goto('/')
  await interactive(page)
  await page.evaluate(() => document.body.setAttribute('data-kept', 'yes'))
  for (const {link, path, heading} of PAGES) {
    await page.getByRole('navigation', {name: 'Footer'}).getByRole('link', {name: link}).click()
    await expect(page).toHaveURL(path)
    await expect(page.getByRole('heading', {level: 1, name: heading})).toBeVisible()
    await expect(page.locator('body')).toHaveAttribute('data-kept', 'yes')
  }
})

test('every footer link is reached by keyboard with a visible focus', async ({page}) => {
  await page.goto('/contact')
  await interactive(page)
  const links = page.getByRole('navigation', {name: 'Footer'}).getByRole('link')
  await links.first().focus()
  for (const link of await links.all()) {
    await expect(link).toBeFocused()
    const outline = await link.evaluate((element) => getComputedStyle(element).outlineStyle)
    expect(outline).not.toBe('none')
    await page.keyboard.press('Tab')
  }
})

test('a signed-in reviewer sees the same footer, and screens for working on code have none', async ({page}) => {
  await asReviewer(page)
  for (const path of WITH_FOOTER) {
    await page.goto(path)
    await expect(page.getByRole('navigation', {name: 'Footer'}).getByRole('link')).toHaveCount(6)
  }
  for (const path of WITHOUT_FOOTER) {
    await page.goto(path)
    await expect(page.locator('#root h1').first()).toBeVisible()
    await expect(page.getByRole('navigation', {name: 'Footer'})).toHaveCount(0)
  }
})

test('without scripts the site pages still hold their text and the footer', async ({browser}) => {
  const context = await browser.newContext({javaScriptEnabled: false})
  const page = await context.newPage()
  for (const {path, heading} of PAGES) {
    await page.goto(path)
    await expect(page.getByRole('heading', {level: 1, name: heading})).toBeVisible()
    await expect(page.getByRole('navigation', {name: 'Footer'}).getByRole('link')).toHaveCount(6)
  }
  await context.close()
})

test('the contact page writes to the contact address', async ({page}) => {
  await page.goto('/contact')
  await expect(page.getByRole('link', {name: 'hello@codecourt.org'})).toHaveAttribute('href', 'mailto:hello@codecourt.org')
})

test('the onboarding wizard keeps its own actions at the bottom and has no footer', async ({page}) => {
  await page.goto('/')
  await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
  await chooseInDialog(page)
  await throughProvider(page, person('footer'))
  await expect(page).toHaveURL(/\/welcome\/github$/)
  await expect(page.locator('.welcome-actions')).toBeVisible()
  await expect(page.locator('.site-footer')).toHaveCount(0)
})
