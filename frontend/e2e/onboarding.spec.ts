import type {Page, Route} from '@playwright/test'
import {chooseInDialog, expect, person, signIn, test, throughGitHub, throughProvider} from './support'

const CASE = '/cases/shield-keeps-worker'
const SHOTS = process.env.LICODE_SHOTS

const call = (page: Page) => page.getByRole('region', {name: 'Make your call'})
const progress = (page: Page) => page.getByRole('list', {name: 'Setup'})
const actions = (page: Page) => page.locator('.welcome-actions')
const chip = (page: Page, name: string) => page.locator('.topic-groups').getByRole('button', {name, exact: true})
const group = (page: Page, name: string) => page.getByRole('group', {name})
const row = (page: Page) => group(page, 'Your topics')
const chips = '.topic-chip[aria-pressed]'
const TOPICS = '**/api/account/topics'
const isSave = (method: string, url: string) => method === 'PUT' && url.endsWith('/api/account/topics')
const saved = (page: Page) => page.waitForResponse((response) => isSave(response.request().method(), response.url()) && response.ok())
const onboarded = async (page: Page) => (await (await page.request.get('/api/me')).json()).account.onboarded

async function shot(page: Page, name: string) {
  if (!SHOTS) return
  await page.screenshot({path: `${SHOTS}/${name}.png`, fullPage: true, animations: 'disabled'})
}

async function noSidewaysScroll(page: Page) {
  const width = page.viewportSize()?.width ?? 0
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
}

async function signInFromHomeWithGoogle(page: Page, subject: string) {
  await page.goto('/')
  await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
  await chooseInDialog(page, 'plain')
  await throughProvider(page, subject)
}

test('a guest signs in from Submit, connects GitHub, keeps four of its own tags and returns to the prepared answer', async ({page}) => {
  const subject = person('wizard')
  const login = person('octo')
  await page.setViewportSize({width: 1280, height: 860})
  await page.goto(CASE)
  await expect(call(page).getByRole('button', {name: 'Sign in to keep my call'})).toBeVisible()
  await page.keyboard.press('2')
  await call(page).getByRole('button', {name: 'Sign in to keep my call'}).click()
  await chooseInDialog(page, 'plain')
  await throughProvider(page, subject)

  await expect(page).toHaveURL(/\/welcome\/github\?next=%2Fcases%2Fshield-keeps-worker$/)
  await expect(page.getByRole('heading', {level: 1, name: 'Practise on the code you write.'})).toBeVisible()
  await expect(progress(page).getByRole('listitem')).toHaveText(['Signed in', 'GitHub', 'Topics'])
  await expect(progress(page).getByRole('listitem').nth(1)).toHaveAttribute('aria-current', 'step')
  await expect(page.getByRole('list', {name: 'What LiCode reads'})).toContainText('Public repositories only')
  await shot(page, 'welcome-github')
  await actions(page).getByRole('button', {name: 'Connect GitHub'}).click()
  await throughGitHub(page, login)

  await expect(page).toHaveURL(/\/welcome\/topics\?next=%2Fcases%2Fshield-keeps-worker$/)
  await expect(progress(page).getByRole('listitem').nth(1)).toHaveText('GitHub')
  await expect(page.getByText(`GitHub connected as @${login}.`)).toHaveCount(0)
  await expect(page.getByText(`From what @${login} pushed in the last two years.`)).toBeVisible()
  await expect(progress(page).getByRole('listitem').nth(2)).toHaveAttribute('aria-current', 'step')
  const mine = group(page, 'In your repositories')
  await expect(mine.getByRole('button', {name: 'FastAPI'})).toBeVisible({timeout: 20_000})
  await expect(row(page).locator(chips)).toHaveText(['Python', 'Go', 'HTTP', 'Command-line interface', 'asyncio'])
  await expect(row(page).locator('.topic-chip[aria-pressed="false"]')).toHaveCount(0)
  await expect(mine.locator(chips)).toHaveText(['FastAPI', 'Django', 'Gin', 'Pydantic'])
  await expect(mine.locator('.topic-chip[aria-pressed="true"]')).toHaveCount(0)
  await expect(row(page).getByRole('button', {name: 'Add a topic'})).toBeVisible()
  await expect(page.getByText('open-source-contributions')).toHaveCount(0)
  await expect(group(page, 'On LiCode').getByRole('button', {name: 'Authentication'})).toHaveAttribute('aria-pressed', 'false')
  await expect(page.getByText('5 selected')).toBeVisible()
  await shot(page, 'welcome-topics')
  await chip(page, 'FastAPI').click()
  await expect(row(page).locator(chips).last()).toHaveText('FastAPI')
  await expect(mine.locator(chips).first()).toHaveText('Django')
  await expect(chip(page, 'Django')).toBeFocused()
  await expect(page.getByRole('status').filter({hasText: 'FastAPI added to your topics'})).toBeAttached()
  await chip(page, 'FastAPI').click()
  await expect(mine.locator(chips).first()).toHaveText('FastAPI')
  await chip(page, 'Go').click()
  await expect(mine.locator(chips).first()).toHaveText('Go')
  await expect(page.getByRole('status').filter({hasText: 'Go removed from your topics'})).toBeAttached()
  await expect(page.getByText('4 selected')).toBeVisible()
  await actions(page).getByRole('button', {name: 'Back to the case'}).click()

  await expect(page).toHaveURL(new RegExp(`${CASE}$`))
  await expect(call(page).getByRole('button', {name: 'Keep my call'})).toBeFocused()
  await page.goto('/')
  await expect(page.getByLabel('Your topics', {exact: true})).toHaveText('asyncio · Command-line interface · HTTP · Python')
  await expect(page.getByText('For engineers who approve code, including code an AI wrote')).toHaveCount(0)
  await shot(page, 'home-topics')
  await page.getByRole('button', {name: 'Edit your topics'}).click()
  await expect(page).toHaveURL(/\/settings\/topics$/)
  await expect(row(page).locator(chips)).toHaveText(['asyncio', 'Command-line interface', 'HTTP', 'Python'])
  await expect(group(page, 'In your repositories').locator(chips).first()).toHaveText('Go')
  await shot(page, 'settings-topics')
})

test('a GitHub sign-in sees only the topics step, and skipping it leaves Home as it was and never asks again', async ({page}) => {
  const login = person('octo')
  await page.goto('/')
  await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
  await page.getByRole('dialog').getByRole('button', {name: 'Continue with GitHub'}).click()
  await throughGitHub(page, login)

  await expect(page).toHaveURL(/\/welcome\/topics$/)
  await expect(progress(page).getByRole('listitem')).toHaveText(['Signed in', 'Topics'])
  await expect(actions(page).getByRole('button', {name: 'Back'})).toHaveCount(0)
  await expect(actions(page).getByRole('button', {name: 'Go to Home'})).toBeEnabled()
  await actions(page).getByRole('button', {name: 'Skip'}).click()

  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByText('For engineers who approve code, including code an AI wrote')).toBeVisible()
  await expect(page.getByLabel('Your topics', {exact: true})).toHaveCount(0)
  await page.getByRole('button', {name: `Account: @${login}`}).click()
  await page.getByRole('menuitem', {name: 'Sign out'}).click()
  await page.getByRole('dialog').getByRole('button', {name: /^Sign out/}).click()
  await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
  await page.getByRole('dialog').getByRole('button', {name: 'Continue with GitHub'}).click()
  await throughGitHub(page, login)
  await expect(page.getByRole('button', {name: `Account: @${login}`})).toBeVisible()
  await expect(page).toHaveURL(/\/$/)
})

test('without GitHub the topics step offers the tags journeys use with none chosen, and the choice leads Home', async ({page}) => {
  const subject = person('random')
  await signInFromHomeWithGoogle(page, subject)
  await expect(page).toHaveURL(/\/welcome\/github$/)
  await actions(page).getByRole('button', {name: 'Skip'}).click()

  await expect(page).toHaveURL(/\/welcome\/topics$/)
  await expect(page.getByText('Pick the ones you work with. Home leads with them.')).toBeVisible()
  await expect(group(page, 'On LiCode').locator(chips)).toHaveCount(19)
  await expect(row(page).locator(chips)).toHaveCount(0)
  await expect(row(page).getByRole('button', {name: 'Add a topic'})).toBeVisible()
  await expect(actions(page).getByRole('button', {name: 'Go to Home'})).toBeDisabled()
  await actions(page).getByRole('button', {name: 'Back'}).click()
  await expect(page).toHaveURL(/\/welcome\/github$/)
  await actions(page).getByRole('button', {name: 'Skip'}).click()

  const offered = await page.locator(chips).allTextContents()
  const pick = offered.find((label) => label === 'asyncio') ?? offered[0]
  await chip(page, pick).click()
  await actions(page).getByRole('button', {name: 'Go to Home'}).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByLabel('Your topics', {exact: true})).toHaveText(pick)
})

test('leaving the wizard part way brings it back at the next sign-in, even after pressing a chip', async ({page}) => {
  const subject = person('later')
  await signInFromHomeWithGoogle(page, subject)
  await expect(page).toHaveURL(/\/welcome\/github$/)
  await actions(page).getByRole('button', {name: 'Skip'}).click()
  await expect(page).toHaveURL(/\/welcome\/topics$/)
  await page.locator(chips).first().click()
  await expect(row(page).locator(chips)).toHaveCount(1)
  await page.goto('/journeys')
  await page.getByRole('button', {name: `Account: ${subject}@example.test`}).click()
  await page.getByRole('menuitem', {name: 'Sign out'}).click()
  await page.getByRole('dialog').getByRole('button', {name: /^Sign out/}).click()
  await signInFromHomeWithGoogle(page, subject)
  await expect(page).toHaveURL(/\/welcome\/github$/)
})

test('Settings saves each change as it happens, the row keeps its order until a reload, and Home follows', async ({page}) => {
  const subject = person('settings')
  await page.goto('/settings/topics')
  await signIn(page, subject, 'plain')
  await expect(page).toHaveURL(/\/settings\/topics$/)
  await expect(page.getByRole('button', {name: 'Save topics'})).toHaveCount(0)
  await expect(page.getByRole('heading', {name: 'Your topics'})).toHaveCount(0)
  await expect(page.locator(chips).first()).toBeVisible()
  const offered = await page.locator(chips).allTextContents()
  const first = offered[0]
  const last = offered[offered.length - 1]

  await Promise.all([saved(page), chip(page, last).click()])
  await Promise.all([saved(page), chip(page, first).click()])
  await expect(row(page).locator(chips)).toHaveText([last, first])
  await page.reload()
  await expect(row(page).locator(chips)).toHaveText([first, last])
  await expect(group(page, 'On LiCode').getByRole('button', {name: first, exact: true})).toHaveCount(0)

  await chip(page, last).click()
  await page.locator('header a').first().click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByLabel('Your topics', {exact: true})).toHaveText(first)

  await page.goto('/settings/topics')
  await Promise.all([saved(page), chip(page, first).click()])
  await page.reload()
  await expect(group(page, 'On LiCode').locator(chips).first()).toBeVisible()
  await expect(row(page).locator(chips)).toHaveCount(0)
  await page.goto('/')
  await expect(page.getByLabel('Your topics', {exact: true})).toHaveCount(0)
})

test('a failed save leaves the chips in place and says so, and Try again sends the latest set', async ({page}) => {
  const subject = person('failed')
  await page.goto('/settings/topics')
  await signIn(page, subject, 'plain')
  await expect(page.locator(chips).first()).toBeVisible()
  const refuse = (route: Route) => {
    if (route.request().method() === 'PUT') return route.fulfill({status: 500, json: {detail: 'refused'}})
    return route.fallback()
  }
  await page.route(TOPICS, refuse)
  const [first, second] = await page.locator(chips).allTextContents()
  await chip(page, first).click()
  await expect(page.getByRole('alert')).toHaveText('Your topics were not saved. Try again')
  await expect(row(page).locator(chips)).toHaveText([first])
  await chip(page, second).click()
  await expect(row(page).locator(chips)).toHaveText([first, second])
  await expect(page.getByRole('alert')).toBeVisible()
  await shot(page, 'settings-topics-failed')

  await page.unroute(TOPICS, refuse)
  await Promise.all([saved(page), page.getByRole('button', {name: 'Try again'}).click()])
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.reload()
  await expect(row(page).locator(chips)).toHaveCount(2)
})

test('an account that left the wizard keeps its preselection on opening Settings, and Home then leads with it', async ({page}) => {
  const login = person('octo')
  await page.goto('/')
  await page.locator('header').getByRole('button', {name: 'Sign in', exact: true}).click()
  await page.getByRole('dialog').getByRole('button', {name: 'Continue with GitHub'}).click()
  await throughGitHub(page, login)
  await expect(page).toHaveURL(/\/welcome\/topics$/)
  await page.goto('/settings/topics')
  await expect(row(page).locator(chips)).toHaveText(['Python', 'Go', 'HTTP', 'Command-line interface', 'asyncio'], {timeout: 20_000})
  await expect.poll(() => onboarded(page), {timeout: 20_000}).toBe(true)
  await page.goto('/')
  await expect(page.getByLabel('Your topics', {exact: true})).toHaveText('asyncio · Command-line interface · Go · HTTP +1')
})

test('an account with nothing selected saves nothing on opening Settings, and its first press finishes onboarding', async ({page}) => {
  const subject = person('empty')
  let saves = 0
  page.on('request', (request) => {
    if (isSave(request.method(), request.url())) saves += 1
  })
  await signInFromHomeWithGoogle(page, subject)
  await expect(page).toHaveURL(/\/welcome\/github$/)
  await page.goto('/settings/topics')
  await expect(group(page, 'On LiCode').locator(chips)).toHaveCount(19)
  await expect(row(page).locator(chips)).toHaveCount(0)
  await page.waitForLoadState('networkidle')
  expect(saves).toBe(0)
  expect(await onboarded(page)).toBe(false)
  await Promise.all([saved(page), group(page, 'On LiCode').locator(chips).first().click()])
  expect(await onboarded(page)).toBe(true)
})

test('a topic chosen without GitHub moves Home to a matching journey, and Review this change opens its case', async ({page}) => {
  const subject = person('suggested')
  const specimen = page.locator('.home-specimen')
  await page.goto('/settings/topics')
  await signIn(page, subject, 'plain')
  await expect(page).toHaveURL(/\/settings\/topics$/)
  await Promise.all([saved(page), group(page, 'On LiCode').getByRole('button', {name: 'Go', exact: true}).click()])
  await page.getByRole('link', {name: 'LiCode home'}).click()
  await expect(specimen).toContainText('kubernetes/kubernetes · Go')
  await page.getByRole('button', {name: 'Review this change'}).click()
  await expect(page).toHaveURL(/\/cases\/kubernetes-bounded-event-workers$/)
})

test('a typed topic lands in the row and saves, a typo offers the tag it most likely meant, and a removed one stays until a reload', async ({page}) => {
  const subject = person('typed')
  await page.goto('/settings/topics')
  await signIn(page, subject, 'plain')
  await expect(page).toHaveURL(/\/settings\/topics$/)
  const field = page.getByRole('textbox', {name: 'Topic to add'})
  await page.getByRole('button', {name: 'Add a topic'}).click()
  await field.fill('rustlang')
  await Promise.all([saved(page), field.press('Enter')])
  await expect(row(page).locator(chips)).toHaveText(['Rust'])
  await expect(page.getByRole('button', {name: 'Add a topic'})).toBeFocused()
  await expect(group(page, 'Added by you')).toHaveCount(0)

  await page.getByRole('button', {name: 'Add a topic'}).click()
  await field.fill('Not A Tag')
  await field.press('Enter')
  await expect(page.getByRole('alert')).toHaveText('Use letters, digits and hyphens, such as machine-learning.')
  await field.fill('terraforn')
  await page.getByRole('button', {name: 'Add this topic'}).click()
  await expect(page.getByRole('status').filter({hasText: 'Did you mean'})).toHaveText('Did you mean Terraform?')
  await shot(page, 'settings-topics-suggestion')
  await Promise.all([saved(page), page.getByRole('button', {name: 'Terraform'}).click()])
  await expect(field).toHaveCount(0)
  await expect(row(page).locator(chips)).toHaveText(['Rust', 'Terraform'])

  await page.reload()
  await expect(row(page).locator(chips)).toHaveText(['Rust', 'Terraform'])
  await expect(group(page, 'Added by you')).toHaveCount(0)
  await Promise.all([saved(page), chip(page, 'Rust').click()])
  await expect(group(page, 'Added by you').locator(chips)).toHaveText(['Rust'])
  await expect(chip(page, 'Rust')).toHaveAttribute('aria-pressed', 'false')
  await Promise.all([saved(page), chip(page, 'Rust').click()])
  await expect(row(page).locator(chips)).toHaveText(['Terraform', 'Rust'])
  await Promise.all([saved(page), chip(page, 'Rust').click()])
  await page.reload()
  await expect(row(page).locator(chips)).toHaveText(['Terraform'])
  await expect(group(page, 'Added by you')).toHaveCount(0)
})

for (const width of [375, 320]) {
  test(`at ${width}px both steps fit, and the actions stay in reach above the topics`, async ({page}) => {
    const subject = person('phone')
    await page.setViewportSize({width, height: 740})
    await signInFromHomeWithGoogle(page, subject)
    await expect(page).toHaveURL(/\/welcome\/github$/)
    await noSidewaysScroll(page)
    await expect(actions(page).getByRole('button', {name: 'Connect GitHub'})).toBeInViewport()
    await shot(page, `welcome-github-${width}`)
    await actions(page).getByRole('button', {name: 'Skip'}).click()
    await expect(group(page, 'On LiCode').locator(chips)).toHaveCount(19)
    await noSidewaysScroll(page)
    await expect(actions(page).getByRole('button', {name: 'Go to Home'})).toBeInViewport()
    await shot(page, `welcome-topics-${width}`)
  })
}
