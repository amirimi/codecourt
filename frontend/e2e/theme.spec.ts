import type {Page} from '@playwright/test'
import {expect, test} from './support'

const LIGHT_GROUND = 'rgb(241, 233, 237)'
const DARK_GROUND = 'rgb(8, 10, 20)'
const DARK_PANEL = 'rgb(24, 29, 51)'
const CASE = '/cases/shield-keeps-worker'
const KEYWORD_LIGHT = 'rgb(215, 58, 73)'
const KEYWORD_DARK = 'rgb(249, 117, 131)'

const html = (page: Page) => page.locator('html')

function ground(page: Page) {
  return page.evaluate(() => getComputedStyle(document.documentElement).backgroundColor)
}

function keyword(page: Page) {
  return page.locator('.diff-view .code-token', {hasText: /^async$/}).first()
}

async function choose(page: Page, name: 'System' | 'Light' | 'Midnight') {
  await page.getByRole('region', {name: 'Appearance'}).getByRole('button', {name, exact: true}).click()
}

test.describe('a dark system', () => {
  test.use({colorScheme: 'dark'})

  test('paints Midnight in the first frame, before the app has run', async ({page}) => {
    await page.route('**/assets/*.js', (route) => route.abort())
    await page.goto('/')
    await expect(html(page)).toHaveAttribute('data-theme', 'dark')
    expect(await ground(page)).toBe(DARK_GROUND)
  })

  test('gets Primer dialogs in the Midnight panel colour', async ({page}) => {
    await page.goto('/')
    await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    expect(await dialog.evaluate((element) => getComputedStyle(element).backgroundColor)).toBe(DARK_PANEL)
  })
})

test('a light system paints the light theme in the first frame', async ({page}) => {
  await page.emulateMedia({colorScheme: 'light'})
  await page.route('**/assets/*.js', (route) => route.abort())
  await page.goto('/')
  await expect(html(page)).toHaveAttribute('data-theme', 'light')
  expect(await ground(page)).toBe(LIGHT_GROUND)
})

test('a choice in Settings overrides the system and survives a reload, and System follows the system live', async ({page}) => {
  await page.emulateMedia({colorScheme: 'light'})
  await page.goto('/settings')
  await choose(page, 'Midnight')
  await expect(html(page)).toHaveAttribute('data-theme', 'dark')
  await page.reload()
  await expect(html(page)).toHaveAttribute('data-theme', 'dark')
  await expect(page.getByRole('region', {name: 'Appearance'}).getByRole('button', {name: 'Midnight'})).toHaveAttribute('aria-pressed', 'true')
  await choose(page, 'System')
  await expect(html(page)).toHaveAttribute('data-theme', 'light')
  await page.emulateMedia({colorScheme: 'dark'})
  await expect(html(page)).toHaveAttribute('data-theme', 'dark')
})

test('switching theme recolours the code with GitHub dark colours and requests nothing', async ({context}) => {
  const casePage = await context.newPage()
  await casePage.emulateMedia({colorScheme: 'light'})
  await casePage.goto(CASE)
  await expect(keyword(casePage)).toHaveCSS('color', KEYWORD_LIGHT)
  const requests: string[] = []
  casePage.on('request', (request) => requests.push(request.url()))

  const settings = await context.newPage()
  await settings.goto('/settings')
  await choose(settings, 'Midnight')

  await expect(html(casePage)).toHaveAttribute('data-theme', 'dark')
  await expect(keyword(casePage)).toHaveCSS('color', KEYWORD_DARK)
  expect(requests).toEqual([])
})

test('a browser that refuses storage stays on System without an error', async ({page}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.addInitScript(() => {
    const getItem = Storage.prototype.getItem
    const setItem = Storage.prototype.setItem
    Storage.prototype.getItem = function (key: string) {
      if (key === 'codecourt-theme') throw new DOMException('blocked', 'SecurityError')
      return getItem.call(this, key)
    }
    Storage.prototype.setItem = function (key: string, value: string) {
      if (key === 'codecourt-theme') throw new DOMException('blocked', 'SecurityError')
      return setItem.call(this, key, value)
    }
  })
  await page.emulateMedia({colorScheme: 'dark'})
  await page.goto('/settings')
  await expect(html(page)).toHaveAttribute('data-theme', 'dark')
  await choose(page, 'Light')
  await expect(html(page)).toHaveAttribute('data-theme', 'light')
  expect(errors).toEqual([])
})
