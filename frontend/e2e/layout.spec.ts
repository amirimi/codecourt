import {type Page} from '@playwright/test'
import {asReviewer, expect, keepCall, test} from './support'

async function insideViewport(page: Page, name: string | RegExp, role: 'button' | 'link') {
  const header = page.locator('header.chrome')
  const box = await header.getByRole(role, {name}).boundingBox()
  const viewport = page.viewportSize()
  expect(box && viewport && box.x >= 0 && box.x + box.width <= viewport.width).toBe(true)
}

for (const width of [375, 320]) {
  test(`at ${width}px the guest's gear and the account button stay in view`, async ({page}) => {
    await page.setViewportSize({width, height: 760})
    await page.goto('/')
    await insideViewport(page, 'Settings', 'link')
    await insideViewport(page, 'Sign in', 'button')
    const subject = await asReviewer(page)
    await insideViewport(page, `Account: ${subject}@example.test`, 'button')
    await expect(page.locator('header.chrome').getByRole('link', {name: 'Settings'})).toHaveCount(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    const nav = page.getByRole('navigation', {name: 'Primary navigation'})
    await expect(nav.getByRole('link', {name: 'Settings'})).toHaveCount(0)
    const fits = await nav.evaluate((element) => element.scrollWidth <= element.clientWidth)
    const fade = await nav.getAttribute('data-more')
    if (width === 375) {
      expect(fits).toBe(true)
      expect(fade).toBeNull()
    }
    if (width === 320 && !fits) {
      expect(fade).toBe('')
      await nav.evaluate((element) => element.scrollTo({left: element.scrollWidth}))
      await expect(nav).not.toHaveAttribute('data-more')
    }
  })
}

async function labelStyles(page: Page) {
  const styles = await page.locator('.rail-heading, .eyebrow').evaluateAll((labels) =>
    labels.map((label) => {
      const style = getComputedStyle(label)
      return `${style.textTransform} ${style.fontWeight} ${style.fontSize}`
    }),
  )
  return [...new Set(styles)]
}

async function weakText(page: Page, selector = '.rail-heading, .eyebrow') {
  return page.locator(selector).evaluateAll((labels) => {
    function channels(color: string) {
      return (color.match(/[\d.]+/g) ?? []).map(Number)
    }
    function luminance([red, green, blue]: number[]) {
      const [r, g, b] = [red, green, blue].map((value) => {
        const unit = value / 255
        if (unit <= 0.03928) return unit / 12.92
        return ((unit + 0.055) / 1.055) ** 2.4
      })
      return 0.2126 * r + 0.7152 * g + 0.0722 * b
    }
    function background(element: Element | null): number[] {
      if (!element) return [255, 255, 255]
      const parts = channels(getComputedStyle(element).backgroundColor)
      if (parts.length === 3 || (parts.length === 4 && parts[3] > 0)) return parts.slice(0, 3)
      return background(element.parentElement)
    }
    return labels
      .filter((label) => label.getClientRects().length > 0)
      .map((label) => {
        const fore = luminance(channels(getComputedStyle(label).color))
        const back = luminance(background(label))
        const ratio = (Math.max(fore, back) + 0.05) / (Math.min(fore, back) + 0.05)
        return {text: label.textContent ?? '', ratio: Math.round(ratio * 100) / 100}
      })
      .filter((label) => label.ratio < 4.5)
  })
}

test('section labels read at AA contrast, and tool labels are sentence case', async ({page}) => {
  await page.goto('/')
  await expect(page.locator('.eyebrow').first()).toBeVisible()
  expect(await weakText(page)).toEqual([])

  await asReviewer(page)
  for (const path of ['/cases/kubernetes-bounded-event-workers', '/cases/netrc-hostname-lookup', '/tracks/cancel-cleanly']) {
    await page.goto(path)
    await expect(page.locator('.rail-heading, .eyebrow, .track-call').first()).toBeVisible()
    expect(await weakText(page)).toEqual([])
    expect((await labelStyles(page)).filter((style) => style !== 'none 600 12px')).toEqual([])
  }

  await page.goto('/cases/kubernetes-bounded-event-workers')
  await keepCall(page)
  expect(await weakText(page)).toEqual([])
})

async function roleOf(page: Page, selector: string) {
  return page.locator(selector).first().evaluate((element) => {
    const root = getComputedStyle(document.documentElement)
    const probe = document.createElement('span')
    document.body.append(probe)
    const resolved: Record<string, string> = {}
    for (const role of ['--code', '--time', '--accent']) {
      probe.style.color = root.getPropertyValue(role)
      resolved[getComputedStyle(probe).color] = role
    }
    probe.remove()
    return resolved[getComputedStyle(element).color] ?? getComputedStyle(element).color
  })
}

test('colour names a role: teal points at code, amber marks history, indigo stays for action', async ({page}) => {
  await page.setViewportSize({width: 1440, height: 900})
  await asReviewer(page)
  await page.goto('/cases/shared-ssl-context')
  await expect(page.locator('.track-code .illustration')).toBeVisible()
  expect(await roleOf(page, '.track-breadcrumb a')).toBe('--time')
  expect(await roleOf(page, '.illustration .citation-link')).toBe('--code')
  const lit = page.locator('.illustration-drawing .node.is-lit rect').first()
  expect(await lit.evaluate((rect) => getComputedStyle(rect).stroke)).toBe(
    await page.evaluate(() => {
      const probe = document.createElement('span')
      probe.style.color = getComputedStyle(document.documentElement).getPropertyValue('--code')
      document.body.append(probe)
      const color = getComputedStyle(probe).color
      probe.remove()
      return color
    }),
  )
  await page.keyboard.press('1')
  const keep = page.getByRole('region', {name: 'Make your call'}).getByRole('button', {name: 'Keep my call'})
  await keep.click()
  await expect(page.locator('#unwind-heading')).toBeFocused()
  expect(await roleOf(page, '.unwind-tab small')).toBe('--time')
  expect(await roleOf(page, '.unwind-heading .glyph')).toBe('--time')
  await page.locator('.unwind-tab').nth(2).click()
  expect(await roleOf(page, '.unwind .citation-link')).toBe('--code')
  expect(await weakText(page, '.citation-link, .unwind-tab small, .track-breadcrumb a')).toEqual([])
})

test('on a wide screen the header keeps one row with the links, the gear and the account button in order', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 800})
  await page.goto('/')
  const header = page.locator('header.chrome')
  const height = await header.evaluate((element) => element.getBoundingClientRect().height)
  expect(Math.round(height)).toBe(49)
  const links = await header.getByRole('navigation', {name: 'Primary navigation'}).getByRole('link').allTextContents()
  expect(links).toEqual(['Practice', 'Investigate', 'History'])
  const history = await header.getByRole('link', {name: 'History'}).boundingBox()
  const gear = await header.getByRole('link', {name: 'Settings'}).boundingBox()
  const signIn = await header.getByRole('button', {name: 'Sign in'}).boundingBox()
  expect(history && gear && signIn && history.x < gear.x && gear.x < signIn.x).toBe(true)
  expect(history && gear && Math.abs(history.y + history.height / 2 - (gear.y + gear.height / 2)) < 4).toBe(true)
})
