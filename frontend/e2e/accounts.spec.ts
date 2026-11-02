import {readFileSync} from 'node:fs'
import {type Page} from '@playwright/test'
import {
  PROVIDER_AUTHORIZE,
  answer,
  chooseInDialog,
  expect,
  freshContext,
  hold,
  offerOneTap,
  person,
  signIn,
  skipWelcome,
  test,
  throughGitHub,
  throughProvider,
} from './support'

const CANCELLATION = '/investigate/inference-request-cancellation'
const TENANT = '/investigate/tenant-profile-cache'
const PRACTICE_ITEM = 'kubernetes-bounded-event-workers'
const DRAFT = `async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await task
    except asyncio.CancelledError:
        audit.append("request cancelled")
        raise
`

function observation(page: Page) {
  return page.locator('#observation')
}

function notice(page: Page) {
  return page.locator('.identity-notice')
}

async function practise(page: Page) {
  await page.goto(`/items/${PRACTICE_ITEM}`)
  await answer(page)
}

async function keepTenantCheck(page: Page) {
  await page.goto(TENANT)
  await expect(page.getByRole('heading', {name: 'Your prediction'})).toBeVisible()
  await expect(page).toHaveURL(/investigation=/)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await page.getByRole('button', {name: 'Run Two tenants, same user id'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Two tenants, same user id'})).toBeVisible()
  await observation(page).getByRole('button', {name: 'Keep this check'}).click()
  await expect(observation(page).getByRole('link', {name: 'open the record →'})).toBeVisible()
  return page.url().replace(/&run=\d+/, '')
}

async function leaveDraft(page: Page) {
  await page.goto(CANCELLATION)
  await expect(page.getByRole('heading', {name: 'Your prediction'})).toBeVisible()
  await expect(page).toHaveURL(/investigation=/)
  await page.getByRole('button', {name: 'Edit run_request'}).click()
  const editor = page.getByRole('textbox', {name: 'Edit the reviewed function'})
  await editor.fill(DRAFT)
  await editor.press('Escape')
  await expect(page.getByText(/Unsaved draft from/)).toBeVisible()
  return page.url()
}

async function signOut(page: Page, subject: string) {
  await page.getByRole('button', {name: `Account: ${subject}@example.test`}).click()
  await page.getByRole('menuitem', {name: 'Sign out'}).click()
}

function storedDrafts(page: Page) {
  return page.evaluate(() => Object.keys(window.localStorage).filter((key) => key.startsWith('licode.draft.')))
}

test('a guest signs in to submit, keeps the prepared answer, a kept check and a draft, then resumes on another device', async ({page, browser}) => {
  const alice = person('alice')
  const tenant = await keepTenantCheck(page)
  const cancellation = await leaveDraft(page)

  await page.goto(`/items/${PRACTICE_ITEM}`)
  await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
  await page.keyboard.press('2')
  await page.getByRole('textbox', {name: 'Reason · optional'}).fill('the watch outlives its owner')
  await page.getByRole('button', {name: 'Leaning'}).click()
  await page.getByRole('button', {name: /^Sign in to submit/}).click()
  await expect(page.getByRole('dialog')).toContainText('1 investigation, 1 kept check and 1 unsaved draft')
  await chooseInDialog(page, 'keep')
  await throughProvider(page, alice)
  await skipWelcome(page)

  await expect(page).toHaveURL(new RegExp(`/items/${PRACTICE_ITEM}$`))
  await expect(notice(page)).toContainText(`Signed in as ${alice}@example.test.`)
  await expect(notice(page)).toContainText('1 investigation and 1 kept check')
  await expect(page.getByRole('button', {name: /^Request changes/})).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('textbox', {name: 'Reason · optional'})).toHaveValue('the watch outlives its owner')
  await expect(page.getByRole('button', {name: 'Leaning'})).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', {name: /^Submit answer/}).click()
  await expect(page.getByRole('heading', {name: 'What happened'})).toBeVisible()
  await expect(page.getByText('“the watch outlives its owner”')).toBeVisible()
  await page.goto(cancellation)
  await expect(page.getByText(/Unsaved draft from/)).toBeVisible()

  const elsewhere = await freshContext(browser)
  const phone = await elsewhere.newPage()
  await phone.goto('/')
  await signIn(phone, alice, 'plain')
  await phone.goto(tenant)
  await expect(observation(phone).getByRole('heading', {name: 'Run 1 · Two tenants, same user id'})).toBeVisible()
  await phone.goto('/history')
  await expect(phone.getByText(/Kept · Two tenants, same user id/)).toBeVisible()
  await expect(phone.getByRole('heading', {name: 'Practice · 1 call'})).toBeVisible()
  await phone.goto(`/items/${PRACTICE_ITEM}`)
  await expect(phone.getByRole('heading', {name: 'What happened'})).toBeVisible()
  await phone.goto(cancellation)
  await expect(phone.getByRole('heading', {name: 'Your prediction'})).toBeVisible()
  await expect(phone.getByText(/Unsaved draft from/)).toHaveCount(0)
  await elsewhere.close()
})

async function accentBackground(page: Page, name: string) {
  return page.getByRole('dialog').getByRole('button', {name}).evaluate((button) => {
    const probe = document.createElement('span')
    probe.style.color = 'var(--accent-fill)'
    document.body.append(probe)
    const accent = getComputedStyle(probe).color
    probe.remove()
    return getComputedStyle(button).backgroundColor === accent
  })
}

async function dialogFits(page: Page) {
  const viewport = page.viewportSize()!
  const box = (await page.getByRole('dialog').boundingBox())!
  expect(box.y).toBeGreaterThanOrEqual(0)
  expect(box.y + box.height).toBeLessThanOrEqual(viewport.height)
  expect(box.x + box.width).toBeLessThanOrEqual(viewport.width)
}

test('the sign-in that guards Submit shows the prepared answer, and returns to Submit without a notice', async ({page}) => {
  const dana = person('dana')
  await page.goto('/')
  await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
  await expect(page.getByRole('dialog', {name: 'Sign in to LiCode'})).toBeVisible()
  await expect(page.locator('.sign-in-answer')).toHaveCount(0)
  await page.getByRole('dialog').getByRole('button', {name: 'Cancel'}).click()

  await page.goto(`/items/${PRACTICE_ITEM}`)
  await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
  await page.keyboard.press('2')
  await page.getByRole('button', {name: 'Leaning'}).click()
  for (const [width, height] of [[1280, 800], [375, 812]]) {
    await page.setViewportSize({width, height})
    await page.getByRole('button', {name: /^Sign in to submit/}).click()
    const dialog = page.getByRole('dialog', {name: 'Sign in to submit'})
    await expect(dialog.locator('.sign-in-answer')).toHaveText('Request changes · Leaning')
    expect(await accentBackground(page, 'Continue with Google')).toBe(true)
    await dialogFits(page)
    if (width === 375) break
    await dialog.getByRole('button', {name: 'Cancel'}).click()
  }
  await chooseInDialog(page, 'plain')
  await throughProvider(page, dana)
  await skipWelcome(page)

  await expect(page.getByRole('button', {name: `Account: ${dana}@example.test`})).toBeVisible()
  await expect(page.getByRole('button', {name: /^Submit answer/})).toBeFocused()
  await expect(notice(page)).toHaveCount(0)
})

test('a guest cannot submit an investigation call, and the prepared call survives signing in', async ({page}) => {
  const erin = person('erin')
  await page.goto(TENANT)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await page.getByRole('button', {name: 'Run Two tenants, same user id'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Two tenants, same user id'})).toBeVisible()
  const call = page.locator('#call')
  await call.getByRole('button', {name: 'Request changes', exact: true}).click()
  await call.getByRole('textbox', {name: 'Reason for your call (optional)'}).fill('profiles leak across tenants')
  await call.getByRole('button', {name: 'Sign in to submit'}).click()
  await expect(page.getByRole('dialog').locator('.sign-in-answer')).toHaveText('Request changes')
  await chooseInDialog(page, 'keep')
  await throughProvider(page, erin)
  await skipWelcome(page)

  await expect(page.getByRole('button', {name: `Account: ${erin}@example.test`})).toBeVisible()
  await expect(call.getByRole('button', {name: 'Request changes', exact: true})).toHaveAttribute('aria-pressed', 'true')
  await expect(call.getByRole('textbox', {name: 'Reason for your call (optional)'})).toHaveValue('profiles leak across tenants')
  await expect(call.getByRole('button', {name: 'Submit call'})).toBeFocused()
  await call.getByRole('button', {name: 'Submit call'}).click()
  await expect(call).toContainText('Request changes on proposed')
})

test('One Tap signs a guest in on the page, keeping the case and the prepared answer', async ({page}) => {
  const frank = person('frank')
  await offerOneTap(page, frank)
  await page.goto(`/items/${PRACTICE_ITEM}`)
  await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
  await page.keyboard.press('3')
  await page.getByRole('textbox', {name: 'Reason · optional'}).fill('I would want the caller first')
  const prompt = page.getByRole('dialog', {name: 'Google One Tap'})
  await prompt.getByRole('button', {name: `Continue as ${frank}`}).click()
  await skipWelcome(page)

  await expect(page.getByRole('button', {name: `Account: ${frank}@example.test`})).toBeVisible()
  await expect(page.getByRole('button', {name: /^Submit answer/})).toBeFocused()
  await expect(notice(page)).toHaveCount(0)
  await expect(page).toHaveURL(new RegExp(`/items/${PRACTICE_ITEM}$`))
  await expect(page.getByRole('button', {name: /^Need more context/})).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('textbox', {name: 'Reason · optional'})).toHaveValue('I would want the caller first')
  await page.getByRole('button', {name: /^Submit answer/}).click()
  await expect(page.getByRole('heading', {name: 'What happened'})).toBeVisible()
})

test('a dismissed One Tap does not return in the same session, and the sign-in button stays', async ({page}) => {
  await offerOneTap(page, person('grace'))
  await page.goto('/')
  const prompt = page.getByRole('dialog', {name: 'Google One Tap'})
  await prompt.getByRole('button', {name: 'Dismiss One Tap'}).click()
  await expect(prompt).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()
  await page.goto(`/items/${PRACTICE_ITEM}`)
  await expect(page.getByRole('heading', {name: 'Your answer'})).toBeVisible()
  await expect(prompt).toHaveCount(0)
})

test('signing into an existing account brings the guest drafts along with its work', async ({page, browser}) => {
  const bob = person('bob')
  const first = await freshContext(browser)
  const laptop = await first.newPage()
  await laptop.goto('/')
  await signIn(laptop, bob, 'plain')
  await practise(laptop)
  await first.close()

  const cancellation = await leaveDraft(page)
  await signIn(page, bob, 'keep')

  await expect(notice(page)).toHaveCount(0)
  await page.goto(cancellation)
  await expect(page.getByText(/Unsaved draft from/)).toBeVisible()
  await page.getByRole('button', {name: 'Continue editing'}).click()
  await expect(page.getByRole('textbox', {name: 'Edit the reviewed function'})).toHaveValue(DRAFT)
})

test('a cancelled sign-in changes nothing, and signing out settles unsaved drafts first', async ({page}) => {
  const carol = person('carol')
  const cancellation = await leaveDraft(page)
  await page.getByRole('button', {name: 'Sign in', exact: true}).click()
  await chooseInDialog(page, 'keep')
  await expect(page).toHaveURL(PROVIDER_AUTHORIZE)
  await page.getByRole('button', {name: 'Cancel'}).click()

  await expect(notice(page)).toContainText('Sign-in was cancelled.')
  await expect(page).toHaveURL(cancellation)
  await expect(page.getByText(/Unsaved draft from/)).toBeVisible()
  await expect(page.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()

  await signIn(page, carol, 'keep')
  await expect(page.getByText(/Unsaved draft from/)).toBeVisible()
  await signOut(page, carol)
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('You have 1 unsaved draft in this browser.')
  await dialog.getByRole('button', {name: 'Delete drafts and sign out'}).click()

  await expect(page.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()
  expect(await storedDrafts(page)).toEqual([])
  await page.goto('/history')
  await expect(page.getByText('Nothing yet.')).toBeVisible()
})

test('an account switch in another tab drops every response still on its way for the previous account', async ({context}) => {
  const alice = person('alice')
  const bob = person('bob')
  const workbench = await context.newPage()
  await workbench.goto('/')
  await signIn(workbench, alice, 'plain')
  await practise(workbench)
  await workbench.goto(TENANT)
  await workbench.getByRole('button', {name: 'Skip prediction'}).click()
  await expect(workbench.locator('#prediction')).toContainText('Skipped')
  const alicesInvestigation = workbench.url()

  const run = await hold(workbench, '**/commands', 'answer')
  await workbench.getByRole('button', {name: 'Run Two tenants, same user id'}).click()
  await run.reached

  const history = await context.newPage()
  const alicesHistory = await hold(history, '**/api/history', 'answer')
  await history.goto('/history')
  await alicesHistory.reached

  const switcher = await context.newPage()
  await switcher.goto('/')
  await signOut(switcher, alice)
  await switcher.getByRole('dialog').getByRole('button', {name: 'Sign out'}).click()
  await expect(switcher.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()
  await signIn(switcher, bob, 'plain')
  const bobsDraft = await leaveDraft(switcher)

  await expect(workbench.getByRole('button', {name: `Account: ${bob}@example.test`})).toBeVisible()
  await run.deliver()
  await expect(workbench).toHaveURL(alicesInvestigation)
  await expect(workbench.getByText('That view could not be loaded.')).toBeVisible()
  await expect(observation(workbench)).toHaveCount(0)

  await alicesHistory.deliver()
  await expect(history.getByRole('button', {name: `Account: ${bob}@example.test`})).toBeVisible()
  await expect(history.getByText('Nothing yet.')).toBeVisible()
  await expect(history.getByText(/grpc|xDS|Two tenants/)).toHaveCount(0)

  await switcher.goto(bobsDraft)
  await expect(switcher.getByText(/Unsaved draft from/)).toBeVisible()
})

test('a run still executing when the account changes in another tab is stopped and recorded for nobody', async ({context}) => {
  const alice = person('alice')
  const bob = person('bob')
  const refusesTwice = JSON.parse(readFileSync(new URL('./fidelity.json', import.meta.url), 'utf8')).find(
    (entry: {variant: string}) => entry.variant === 'refuses cancellation twice',
  ).source
  const workbench = await context.newPage()
  const posted: string[] = []
  workbench.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/commands')) posted.push(request.postData() ?? '')
  })
  await workbench.goto('/')
  await signIn(workbench, alice, 'plain')
  await workbench.goto(CANCELLATION)
  await workbench.getByRole('button', {name: 'Skip prediction'}).click()
  await expect(workbench.locator('#prediction')).toContainText('Skipped')
  await workbench.getByRole('button', {name: 'Edit run_request'}).click()
  await workbench.getByRole('textbox', {name: 'Edit the reviewed function'}).fill(refusesTwice)
  await workbench.getByRole('button', {name: /Save snapshot/}).click()
  await expect(workbench.getByRole('textbox', {name: 'Edit the reviewed function'})).toHaveCount(0)
  const alicesInvestigation = workbench.url()
  await workbench.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()
  await expect(workbench.getByRole('button', {name: 'Stop Cancel after the worker starts'})).toBeVisible()

  const switcher = await context.newPage()
  await switcher.goto('/')
  await signOut(switcher, alice)
  await switcher.getByRole('dialog').getByRole('button', {name: 'Sign out'}).click()
  await expect(switcher.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()
  await signIn(switcher, bob, 'plain')

  await expect(workbench.getByRole('button', {name: `Account: ${bob}@example.test`})).toBeVisible()
  await expect(workbench.getByRole('button', {name: 'Stop Cancel after the worker starts'})).toHaveCount(0)
  await workbench.waitForTimeout(11_000)
  expect(posted.filter((body) => body.includes('"kind":"run"'))).toEqual([])
  await expect(workbench).toHaveURL(alicesInvestigation)
  await expect(observation(workbench)).toHaveCount(0)

  await signOut(switcher, bob)
  await switcher.getByRole('dialog').getByRole('button', {name: 'Sign out'}).click()
  await signIn(switcher, alice, 'plain')
  await switcher.goto(alicesInvestigation)
  await expect(observation(switcher)).toContainText('No check has run yet.')
})

test('signing out everywhere ends other devices, and the owner can export and then delete everything', async ({browser}) => {
  const dana = person('dana')
  const one = await freshContext(browser)
  const two = await freshContext(browser)
  const first = await one.newPage()
  const second = await two.newPage()
  for (const page of [first, second]) {
    await page.goto('/')
    await signIn(page, dana, 'plain')
  }

  await first.goto('/settings')
  await first.getByRole('button', {name: 'More sign-out options'}).click()
  await first.getByRole('menuitem', {name: 'Sign out everywhere…'}).click()
  await first.getByRole('dialog').getByRole('button', {name: 'Sign out'}).click()
  await expect(first.getByRole('heading', {name: 'A guest in this browser.'})).toBeVisible()
  await second.reload()
  await expect(notice(second)).toContainText('Your sign-in ended.')
  await expect(second.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()

  await signIn(second, dana, 'plain')
  await practise(second)
  await second.goto('/settings/data')
  await expect(second.getByText('1 practice call saved.')).toBeVisible()
  const download = second.waitForEvent('download')
  await second.getByRole('link', {name: 'Download my activity'}).click()
  const exported = JSON.parse(readFileSync(await (await download).path(), 'utf8'))
  expect(exported.owner.account.email).toBe(`${dana}@example.test`)
  expect(exported.practice.map((call: {item: string}) => call.item)).toEqual([PRACTICE_ITEM])

  await second.getByRole('region', {name: 'Danger zone'}).getByRole('button', {name: 'Delete…'}).click()
  const dialog = second.getByRole('dialog', {name: 'Delete my account and activity?'})
  const confirm = dialog.getByRole('button', {name: 'Delete my account and activity'})
  await expect(confirm).toBeDisabled()
  await dialog.getByRole('textbox', {name: /Type “delete my activity” to confirm/}).fill('delete my activity')
  await confirm.click()
  await expect(second).toHaveURL('/')
  await expect(second.getByRole('button', {name: 'Sign in', exact: true})).toBeVisible()
  await second.goto('/')
  await signIn(second, dana, 'plain')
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
  await chooseInDialog(page, 'plain')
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
  await page.getByRole('menuitem', {name: 'What LiCode kept'}).click()
  return page.getByRole('dialog', {name: 'What LiCode kept from GitHub'})
}

test('a guest signs in with GitHub, finds what LiCode kept behind the row, and cannot disconnect the only way in', async ({page}) => {
  const login = person('octo')
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/archive')
  await page.getByRole('button', {name: 'Sign in', exact: true}).click()
  await expect(page.getByRole('dialog')).toContainText('From GitHub')
  await page.getByRole('dialog').getByRole('button', {name: 'Continue with GitHub'}).click()
  await throughGitHub(page, login)
  await skipWelcome(page)

  await expect(page).toHaveURL(/\/archive$/)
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
  await signIn(page, subject, 'plain')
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

test('the account menu names who is signed in, reaches Settings and sharing, and repeats no header link', async ({page}) => {
  const subject = person('menu')
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto('/')
  await signIn(page, subject, 'plain')
  await page.getByRole('button', {name: `Account: ${subject}@example.test`}).click()
  const menu = page.getByRole('menu')
  await expect(page.getByText(`${subject}@example.test`, {exact: true}).last()).toBeVisible()
  const items = await menu.getByRole('menuitem').allTextContents()
  expect(items).toEqual(['Settings', 'Share LiCode', 'Sign out'])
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
  await expect(page).toHaveTitle('Topics · Settings · LiCode')
})
