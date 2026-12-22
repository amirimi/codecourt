import {readFileSync} from 'node:fs'
import {type Page} from '@playwright/test'
import {
  PROVIDER_AUTHORIZE,
  chooseInDialog,
  expect,
  freshContext,
  hold,
  interactive,
  keepCall,
  offerOneTap,
  person,
  settled,
  signIn,
  skipWelcome,
  test,
  throughGitHub,
  throughProvider,
} from './support'

const CASE = 'kubernetes-bounded-event-workers'
const NOTE = 'Your condition or concern (optional)'

function notice(page: Page) {
  return page.locator('.identity-notice')
}

function call(page: Page) {
  return page.getByRole('dialog', {name: 'Make your call'})
}

function direction(page: Page, index: number) {
  return call(page).locator('.journey-direction input').nth(index)
}

async function practise(page: Page) {
  await page.goto(`/cases/${CASE}`)
  await keepCall(page)
}

async function signOut(page: Page, subject: string) {
  await page.getByRole('button', {name: `Account: ${subject}@example.test`}).click()
  await page.getByRole('menuitem', {name: 'Sign out'}).click()
}

test('a guest signs in to keep a call, keeps the prepared call, then resumes on another device', async ({page, browser}) => {
  const alice = person('alice')
  await page.goto(`/cases/${CASE}`)
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await page.keyboard.press('2')
  await call(page).getByRole('textbox', {name: NOTE}).fill('the watch outlives its owner')
  await call(page).getByRole('button', {name: 'Sign in to submit'}).click()
  await chooseInDialog(page)
  await throughProvider(page, alice)
  await skipWelcome(page)

  await expect(page).toHaveURL(new RegExp(`/cases/${CASE}$`))
  await expect(notice(page)).toHaveCount(0)
  await expect(direction(page, 1)).toBeChecked()
  await expect(call(page).getByRole('textbox', {name: NOTE})).toHaveValue('the watch outlives its owner')
  await call(page).getByRole('button', {name: 'Submit'}).click()
  await expect(page.locator('#comparison')).toBeFocused()
  await expect(page.getByRole('region', {name: 'Your call'})).toContainText('the watch outlives its owner')

  const elsewhere = await freshContext(browser)
  const phone = await elsewhere.newPage()
  await phone.goto('/')
  await signIn(phone, alice)
  await phone.goto('/history')
  await expect(phone.getByRole('list', {name: 'Your work, newest first'}).getByRole('listitem')).toHaveCount(1)
  await phone.goto(`/cases/${CASE}`)
  await expect(phone.getByRole('region', {name: 'Your call'})).toBeVisible()
  await elsewhere.close()
})

async function dialogFits(page: Page) {
  const viewport = page.viewportSize()!
  await settled(page.getByRole('dialog'))
  const box = (await page.getByRole('dialog').boundingBox())!
  expect(box.y).toBeGreaterThanOrEqual(0)
  expect(box.y + box.height).toBeLessThanOrEqual(viewport.height)
  expect(box.x + box.width).toBeLessThanOrEqual(viewport.width)
}

test('the sign-in that guards Keep my call shows the prepared call, and returns to it without a notice', async ({page}) => {
  const dana = person('dana')
  await page.goto('/')
  await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
  await expect(page.getByRole('dialog', {name: 'Sign in to CodeCourt'})).toBeVisible()
  await expect(page.locator('.sign-in-answer')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(page.locator('header').getByRole('button', {name: 'Sign in', exact: true})).toBeFocused()

  await page.goto(`/cases/${CASE}`)
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await page.keyboard.press('2')
  const chosen = await call(page).locator('.journey-direction:has(input:checked) .journey-direction-label').innerText()
  for (const [width, height] of [[1280, 800], [375, 812]]) {
    await page.setViewportSize({width, height})
    if (!(await call(page).isVisible())) await page.getByRole('button', {name: 'Make your call'}).click()
    await call(page).getByRole('button', {name: 'Sign in to submit'}).click()
    const dialog = page.getByRole('dialog')
    await expect(dialog.locator('.sign-in-answer')).toHaveText(chosen)
    await dialogFits(page)
    if (width === 375) break
    await dialog.getByRole('button', {name: 'Close'}).click()
  }
  await chooseInDialog(page)
  await throughProvider(page, dana)
  await skipWelcome(page)

  await expect(page.getByRole('button', {name: `Account: ${dana}@example.test`})).toBeVisible()
  await expect(call(page).getByRole('button', {name: 'Submit'})).toBeFocused()
  await expect(notice(page)).toHaveCount(0)
})

test('One Tap signs a guest in on the page, keeping the case and the prepared call', async ({page}) => {
  const frank = person('frank')
  await offerOneTap(page, frank)
  await page.goto(`/cases/${CASE}`)
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await page.keyboard.press('3')
  await call(page).getByRole('textbox', {name: NOTE}).fill('I would want the caller first')
  const prompt = page.getByRole('dialog', {name: 'Google One Tap'})
  await prompt.getByRole('button', {name: `Continue as ${frank}`}).click()
  await skipWelcome(page)

  await expect(page.getByRole('button', {name: `Account: ${frank}@example.test`})).toBeVisible()
  await expect(call(page).getByRole('button', {name: 'Submit'})).toBeFocused()
  await expect(notice(page)).toHaveCount(0)
  await expect(page).toHaveURL(new RegExp(`/cases/${CASE}$`))
  await expect(direction(page, 2)).toBeChecked()
  await expect(call(page).getByRole('textbox', {name: NOTE})).toHaveValue('I would want the caller first')
  await call(page).getByRole('button', {name: 'Submit'}).click()
  await expect(page.locator('#comparison')).toBeFocused()
})

test('a dismissed One Tap does not return in the same session, and the sign-in button stays', async ({page}) => {
  await offerOneTap(page, person('grace'))
  await page.goto('/')
  const prompt = page.getByRole('dialog', {name: 'Google One Tap'})
  await prompt.getByRole('button', {name: 'Dismiss One Tap'}).click()
  await expect(prompt).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()
  await page.goto(`/cases/${CASE}`)
  await expect(page.getByRole('button', {name: 'Make your call'})).toBeVisible()
  await expect(prompt).toHaveCount(0)
})

test('a cancelled sign-in changes nothing, and signing out asks once', async ({page}) => {
  const carol = person('carol')
  await page.goto(`/cases/${CASE}`)
  await page.getByRole('button', {name: 'Sign in', exact: true}).click()
  await chooseInDialog(page)
  await expect(page).toHaveURL(PROVIDER_AUTHORIZE)
  await page.getByRole('button', {name: 'Cancel'}).click()

  await expect(notice(page)).toContainText('Sign-in was cancelled.')
  await expect(page).toHaveURL(new RegExp(`/cases/${CASE}$`))
  await expect(page.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()

  await signIn(page, carol)
  await signOut(page, carol)
  const dialog = page.getByRole('dialog', {name: 'Sign out of CodeCourt?'})
  await dialog.getByRole('button', {name: 'Sign out'}).click()

  await expect(page.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()
  await page.goto('/history')
  await expect(page.getByText('Nothing yet.')).toBeVisible()
})

test('an account switch in another tab drops every response still on its way for the previous account', async ({context}) => {
  const alice = person('alice')
  const bob = person('bob')
  const first = await context.newPage()
  await first.goto('/')
  await signIn(first, alice)
  await practise(first)

  const history = await context.newPage()
  const alicesHistory = await hold(history, '**/api/history', 'answer')
  await history.goto('/history')
  await alicesHistory.reached

  const switcher = await context.newPage()
  await switcher.goto('/')
  await signOut(switcher, alice)
  await switcher.getByRole('dialog').getByRole('button', {name: 'Sign out'}).click()
  await expect(switcher.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()
  await signIn(switcher, bob)

  await alicesHistory.deliver()
  await expect(history.getByRole('button', {name: `Account: ${bob}@example.test`})).toBeVisible()
  await expect(history.getByText('Nothing yet.')).toBeVisible()
  await expect(history.getByText(/Kubernetes|bounded/i)).toHaveCount(0)
})

test('signing out everywhere ends other devices, and the owner can export and then delete everything', async ({browser}) => {
  const dana = person('dana')
  const one = await freshContext(browser)
  const two = await freshContext(browser)
  const first = await one.newPage()
  const second = await two.newPage()
  for (const page of [first, second]) {
    await page.goto('/')
    await signIn(page, dana)
  }

  await first.goto('/settings')
  await first.getByRole('button', {name: 'More sign-out options'}).click()
  await first.getByRole('menuitem', {name: 'Sign out everywhere…'}).click()
  await first.getByRole('dialog').getByRole('button', {name: 'Sign out'}).click()
  await expect(first.getByRole('heading', {name: 'A guest in this browser.'})).toBeVisible()
  await second.reload()
  await expect(notice(second)).toContainText('Your sign-in ended.')
  await expect(second.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()

  await signIn(second, dana)
  await practise(second)
  await second.goto('/settings/data')
  await expect(second.getByText('1 call saved.')).toBeVisible()
  const download = second.waitForEvent('download')
  await second.getByRole('link', {name: 'Download my activity'}).click()
  const exported = JSON.parse(readFileSync(await (await download).path(), 'utf8'))
  expect(exported.owner.account.email).toBe(`${dana}@example.test`)
  expect(exported.case_attempts.map((attempt: {case: string}) => attempt.case)).toEqual([CASE])

  await second.getByRole('region', {name: 'Danger zone'}).getByRole('button', {name: 'Delete…'}).click()
  const dialog = second.getByRole('dialog', {name: 'Delete my account and activity?'})
  const confirm = dialog.getByRole('button', {name: 'Delete my account and activity'})
  await expect(confirm).toBeDisabled()
  await dialog.getByRole('textbox', {name: /Type “delete my activity” to confirm/}).fill('delete my activity')
  await confirm.click()
  await expect(second).toHaveURL('/')
  await expect(second.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()
  await second.goto('/')
  await signIn(second, dana)
  await second.goto('/history')
  await expect(second.getByText('Nothing yet.')).toBeVisible()
  await one.close()
  await two.close()
})

const PHOTO_HOST = 'https://photos.example.test'
const ONE_PIXEL_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
)

async function signInWithPhoto(page: Page, subject: string, picture: string) {
  await page.goto('/')
  await page.getByRole('button', {name: 'Sign in', exact: true}).click()
  await chooseInDialog(page)
  await expect(page).toHaveURL(PROVIDER_AUTHORIZE)
  await page.getByRole('textbox', {name: 'Test person'}).fill(subject)
  await page.getByRole('textbox', {name: 'Test picture'}).fill(picture)
  await page.getByRole('button', {name: 'Continue as this person'}).click()
}

test('the header shows the Google photo without a referrer, and the person icon when the photo fails', async ({page}) => {
  const referrers: Array<string | undefined> = []
  await page.context().route(`${PHOTO_HOST}/**`, async (route) => {
    referrers.push(route.request().headers()['referer'])
    if (route.request().url().endsWith('/missing.png')) {
      await route.fulfill({status: 404, body: ''})
      return
    }
    await route.fulfill({contentType: 'image/png', body: ONE_PIXEL_PNG})
  })
  await page.setViewportSize({width: 375, height: 812})
  await page.goto('/')
  await interactive(page)
  const guestHeight = await page.locator('header.chrome').evaluate((element) => element.clientHeight)

  const subject = person('photo')
  await signInWithPhoto(page, subject, `${PHOTO_HOST}/${subject}.png`)
  const button = page.getByRole('button', {name: `Account: ${subject}@example.test`})
  await expect(button).toBeVisible()
  const photo = button.locator('img.chrome-account-photo')
  await expect(photo).toHaveAttribute('src', `${PHOTO_HOST}/${subject}.png`)
  await expect.poll(() => photo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(1)
  expect(referrers).not.toHaveLength(0)
  expect(referrers.every((referrer) => referrer === undefined)).toBe(true)
  expect(await page.locator('header.chrome').evaluate((element) => element.clientHeight)).toBe(guestHeight)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)

  await page.getByRole('button', {name: `Account: ${subject}@example.test`}).click()
  await page.getByRole('menuitem', {name: 'Sign out'}).click()
  await page.getByRole('dialog').getByRole('button', {name: 'Sign out', exact: true}).click()
  await expect(page.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()

  await signInWithPhoto(page, subject, `${PHOTO_HOST}/missing.png`)
  const again = page.getByRole('button', {name: `Account: ${subject}@example.test`})
  await expect(again).toBeVisible()
  await expect(again.locator('img')).toHaveCount(0)
  await expect(again.locator('svg.octicon-person')).toBeVisible()
})

async function noSidewaysScroll(page: Page) {
  const width = page.viewportSize()?.width ?? 0
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

const providers = (page: Page) => page.getByRole('region', {name: 'Sign-in'})
const githubRow = (page: Page) => providers(page).getByRole('listitem').filter({has: page.getByRole('heading', {name: 'GitHub'})})

async function keptFromGitHub(page: Page) {
  await githubRow(page).getByRole('button', {name: 'More GitHub options'}).click()
  await page.getByRole('menuitem', {name: 'What CodeCourt kept'}).click()
  return page.getByRole('dialog', {name: 'What CodeCourt kept from GitHub'})
}

test('a guest signs in with GitHub, finds what CodeCourt kept behind the row, and cannot disconnect the only way in', async ({page}) => {
  const login = person('octo')
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/journeys')
  await page.getByRole('button', {name: 'Sign in', exact: true}).click()
  await expect(page.getByRole('dialog')).toContainText('CodeCourt never asks for private code.')
  await page.getByRole('dialog').getByRole('button', {name: 'Continue with GitHub'}).click()
  await throughGitHub(page, login)
  await skipWelcome(page)

  await expect(page).toHaveURL(/\/journeys$/)
  await page.getByRole('button', {name: `Account: @${login}`}).click()
  await page.getByRole('menuitem', {name: 'Settings'}).click()
  await expect(page).toHaveURL(/\/settings$/)
  await expect(page.locator('header').getByRole('link', {name: 'Settings'})).toHaveCount(0)

  await expect(githubRow(page)).toContainText(`@${login} · your sign-in method`)
  await expect(githubRow(page)).not.toContainText('Python')
  const kept = await keptFromGitHub(page)
  await expect(kept).toContainText('keeps 3 of your 5 public repositories')
  await expect(kept.getByLabel('Most used languages')).toContainText('Python')
  await kept.getByRole('button', {name: 'Done'}).click()
  await githubRow(page).getByRole('button', {name: 'More GitHub options'}).click()
  await expect(page.getByRole('menuitem', {name: 'Disconnect'})).toHaveCount(0)
})

test('a Google account connects GitHub from Settings and disconnects it after confirming', async ({page}) => {
  const subject = person('google')
  const login = person('octo')
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/settings')
  await signIn(page, subject)
  await expect(githubRow(page)).toContainText('Not connected.')
  await githubRow(page).getByRole('button', {name: 'Connect'}).click()
  await throughGitHub(page, login)

  await expect(page).toHaveURL(/\/settings$/)
  await expect(page.getByText(`GitHub connected as @${login}.`)).toBeVisible()
  await expect(githubRow(page)).toContainText(`@${login}`)
  await page.reload()
  await expect(githubRow(page)).toContainText(`@${login}`)
  await githubRow(page).getByRole('button', {name: 'More GitHub options'}).click()
  await page.getByRole('menuitem', {name: 'Disconnect'}).click()
  const dialog = page.getByRole('dialog', {name: 'Disconnect GitHub?'})
  await dialog.getByRole('button', {name: 'Cancel'}).click()
  await expect(githubRow(page)).toContainText(`@${login}`)
  await githubRow(page).getByRole('button', {name: 'More GitHub options'}).click()
  await page.getByRole('menuitem', {name: 'Disconnect'}).click()
  await dialog.getByRole('button', {name: 'Disconnect'}).click()
  await expect(githubRow(page)).toContainText('Not connected.')
  await page.goBack()
  await expect(page).not.toHaveURL(/\/settings$/)
})

test('the old Connections and Stack addresses land on Account', async ({page}) => {
  for (const path of ['/settings/connections', '/settings/stack']) {
    await page.goto(path)
    await expect(page).toHaveURL(/\/settings$/)
    await expect(page.getByRole('navigation', {name: 'Settings sections'}).getByRole('link', {name: 'Account'})).toHaveAttribute('aria-current', 'page')
  }
})

test('the account menu names who is signed in, reaches History, Settings and sharing, and repeats no header link', async ({page}) => {
  const subject = person('menu')
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/')
  await signIn(page, subject)
  await page.getByRole('button', {name: `Account: ${subject}@example.test`}).click()
  const menu = page.getByRole('menu')
  await expect(page.getByText(`${subject}@example.test`, {exact: true}).last()).toBeVisible()
  const items = await menu.getByRole('menuitem').allTextContents()
  expect(items).toEqual(['History', 'Settings', 'Share CodeCourt', 'Sign out'])
  const links = await page.getByRole('navigation', {name: 'Primary navigation'}).getByRole('link').allTextContents()
  expect(links.filter((link) => items.includes(link))).toEqual([])
  await menu.getByRole('menuitem', {name: 'Settings'}).click()
  await expect(page).toHaveURL(/\/settings$/)
})

for (const width of [375, 320]) {
  test(`at ${width}px every settings section fits and its tabs reach every section`, async ({browser}) => {
    const context = await freshContext(browser)
    const page = await context.newPage()
    const login = person('octo-phone')
    await page.setViewportSize({width, height: 812})
    await page.goto('/settings')
    await page.getByRole('region', {name: 'Profile'}).getByRole('button', {name: 'Sign in'}).click()
    await page.getByRole('dialog').getByRole('button', {name: 'Continue with GitHub'}).click()
    await throughGitHub(page, login)
    await skipWelcome(page)
    const tabs = page.getByRole('navigation', {name: 'Settings sections'})
    for (const section of ['Account', 'Topics', 'Data and privacy']) {
      await tabs.getByRole('link', {name: section}).click()
      await expect(tabs.getByRole('link', {name: section})).toHaveAttribute('aria-current', 'page')
      await noSidewaysScroll(page)
    }
    await tabs.getByRole('link', {name: 'Account'}).click()
    const kept = await keptFromGitHub(page)
    await expect(kept).toBeVisible()
    await noSidewaysScroll(page)
    await context.close()
  })
}

test('the settings sections work from the keyboard alone', async ({page}) => {
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/settings')
  const tabs = page.getByRole('navigation', {name: 'Settings sections'})
  await tabs.getByRole('link', {name: 'Account'}).focus()
  await page.keyboard.press('Tab')
  await expect(tabs.getByRole('link', {name: 'Topics'})).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/settings\/topics$/)
  await expect(page).toHaveTitle('Topics · Settings · CodeCourt')
})
