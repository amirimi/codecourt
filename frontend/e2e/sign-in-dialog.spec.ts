import type {Page} from '@playwright/test'
import {GITHUB_AUTHORIZE, PROVIDER_AUTHORIZE, expect, hold, settled, test} from './support'

const LOGIN = /\/api\/auth\/(?:github\/)?login$/

async function open(page: Page) {
  await page.goto('/')
  await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
  const dialog = page.getByRole('dialog', {name: 'Sign in to LiCode'})
  await expect(dialog).toBeVisible()
  return dialog
}

for (const viewport of [{width: 1280, height: 800}, {width: 375, height: 812}, {width: 320, height: 568}]) {
  for (const colorScheme of ['light', 'dark'] as const) {
    test(`the dialog fits with large buttons at ${viewport.width}px in ${colorScheme}`, async ({page}) => {
      await page.setViewportSize(viewport)
      await page.emulateMedia({colorScheme})
      const dialog = await open(page)
      await settled(dialog)
      const box = (await dialog.boundingBox())!
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.y).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(viewport.width)
      expect(box.y + box.height).toBeLessThanOrEqual(viewport.height)
      const overflow = await dialog.evaluate((element) => element.scrollWidth - element.clientWidth)
      expect(overflow).toBeLessThanOrEqual(0)
      const edge = (await dialog.getByRole('heading').boundingBox())!.x
      expect(Math.abs((await dialog.getByRole('button', {name: 'Continue with GitHub'}).boundingBox())!.x - edge)).toBeLessThanOrEqual(1)
      const names = await dialog.getByRole('button', {name: /^Continue with/}).allInnerTexts()
      expect(names.map((name) => name.trim())).toEqual(['Continue with GitHub', 'Continue with Google'])
      for (const button of await dialog.getByRole('button', {name: /^Continue with/}).all()) {
        expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(56)
      }
    })
  }
}

test('the dialog says little, starts on GitHub and gives focus back when it closes', async ({page}) => {
  const dialog = await open(page)
  const words = (await dialog.innerText()).split(/\s+/).filter((word) => /\w/.test(word))
  expect(words.length).toBeLessThanOrEqual(25)
  await expect(dialog.getByRole('button', {name: 'Continue with GitHub'})).toBeFocused()
  await expect(dialog.getByRole('button', {name: 'Cancel'})).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(page.locator('header').getByRole('button', {name: 'Sign in', exact: true})).toBeFocused()
})

test('each provider starts its own flow', async ({page}) => {
  let dialog = await open(page)
  await dialog.getByRole('button', {name: 'Continue with GitHub'}).click()
  await expect(page).toHaveURL(GITHUB_AUTHORIZE)
  dialog = await open(page)
  await dialog.getByRole('button', {name: 'Continue with Google'}).click()
  await expect(page).toHaveURL(PROVIDER_AUTHORIZE)
})

test('while a provider opens both buttons wait, and a failure says why and lets go', async ({page}) => {
  const held = await hold(page, LOGIN, 'request')
  const dialog = await open(page)
  await dialog.getByRole('button', {name: 'Continue with GitHub'}).click()
  await held.reached
  await expect(dialog.getByRole('button', {name: 'Opening GitHub…'})).toBeDisabled()
  await expect(dialog.getByRole('button', {name: 'Continue with Google'})).toBeDisabled()
  await expect(dialog.getByRole('status')).toHaveText('Opening GitHub…')
  await page.unrouteAll({behavior: 'ignoreErrors'})
  await page.reload()
  await page.route(LOGIN, (route) => route.abort())
  const again = await open(page)
  await again.getByRole('button', {name: 'Continue with GitHub'}).click()
  await expect(again.getByRole('status')).not.toHaveText('')
  await expect(again.getByRole('status')).toBeVisible()
  await expect(again.getByRole('button', {name: 'Continue with GitHub'})).toBeEnabled()
})

test('Privacy and Terms open beside the dialog', async ({page}) => {
  const dialog = await open(page)
  for (const [name, path] of [['Privacy', '/privacy'], ['Terms', '/terms']]) {
    const link = dialog.getByRole('link', {name})
    await expect(link).toHaveAttribute('href', path)
    await expect(link).toHaveAttribute('target', '_blank')
  }
})

for (const provider of ['GitHub', 'Google']) {
  for (const keep of [true, false]) {
    test(`with saved work, ${provider} is told keep ${keep}`, async ({page}) => {
      await page.goto('/investigate/tenant-profile-cache')
      await page.getByRole('button', {name: 'Skip prediction'}).click()
      await expect(page.getByRole('button', {name: 'Run Two tenants, same user id'})).toBeVisible()
      const dialog = await open(page)
      const checkbox = dialog.getByRole('checkbox', {name: 'Add 1 investigation from this browser to my account'})
      await expect(checkbox).toBeChecked()
      if (!keep) await checkbox.uncheck()
      const asked = page.waitForRequest(LOGIN)
      await dialog.getByRole('button', {name: `Continue with ${provider}`}).click()
      expect((await asked).postDataJSON()).toMatchObject({keep_guest_work: keep})
    })
  }
}
