import type {Page} from '@playwright/test'
import {chooseInDialog, expect, person, signIn, test, throughGitHub, throughProvider} from './support'

const CASE = '/cases/shield-keeps-worker'
const SHOTS = process.env.LICODE_SHOTS

const rail = (page: Page) => page.getByRole('complementary', {name: 'Answer this case'})
const progress = (page: Page) => page.getByRole('list', {name: 'Setup'})
const actions = (page: Page) => page.locator('.welcome-actions')
const chip = (page: Page, name: string) => page.locator('.topic-groups').getByRole('button', {name, exact: true})
const group = (page: Page, name: string) => page.getByRole('group', {name})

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
  await expect(rail(page).getByRole('button', {name: /^Sign in to submit/})).toBeVisible()
  await page.keyboard.press('2')
  await rail(page).getByRole('button', {name: /^Sign in to submit/}).click()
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
  await expect(mine.locator('.topic-chip[aria-pressed]')).toHaveText(['Python', 'Go', 'HTTP', 'Command-line interface', 'asyncio', 'FastAPI', 'Django', 'Gin', 'Pydantic'])
  await expect(mine.getByRole('button', {name: 'Add a topic'})).toBeVisible()
  await expect(page.getByText('open-source-contributions')).toHaveCount(0)
  await expect(chip(page, 'FastAPI')).toHaveAttribute('aria-pressed', 'false')
  for (const name of ['Python', 'Go', 'HTTP', 'Command-line interface', 'asyncio']) {
    await expect(chip(page, name)).toHaveAttribute('aria-pressed', 'true')
  }
  await expect(group(page, 'On LiCode').getByRole('button', {name: 'Authentication'})).toHaveAttribute('aria-pressed', 'false')
  await expect(page.getByText('5 selected')).toBeVisible()
  await shot(page, 'welcome-topics')
  await chip(page, 'Go').click()
  await expect(chip(page, 'Go')).toHaveAttribute('aria-pressed', 'false')
  await expect(page.getByText('4 selected')).toBeVisible()
  await actions(page).getByRole('button', {name: 'Back to the case'}).click()

  await expect(page).toHaveURL(new RegExp(`${CASE}$`))
  await expect(rail(page).getByRole('button', {name: /^Submit answer/})).toBeFocused()
  await page.goto('/')
  await expect(page.getByLabel('Your topics', {exact: true})).toHaveText('asyncio · Command-line interface · HTTP · Python')
  await expect(page.getByText('For engineers who approve code, including code an AI wrote')).toHaveCount(0)
  await shot(page, 'home-topics')
  await page.getByRole('button', {name: 'Edit your topics'}).click()
  await expect(page).toHaveURL(/\/settings\/topics$/)
  await expect(chip(page, 'Python')).toHaveAttribute('aria-pressed', 'true')
  await expect(chip(page, 'Go')).toHaveAttribute('aria-pressed', 'false')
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

test('without GitHub the topics step offers the tags tracks use with none chosen, and the choice leads Home', async ({page}) => {
  const subject = person('random')
  await signInFromHomeWithGoogle(page, subject)
  await expect(page).toHaveURL(/\/welcome\/github$/)
  await actions(page).getByRole('button', {name: 'Skip'}).click()

  await expect(page).toHaveURL(/\/welcome\/topics$/)
  await expect(page.getByText('Pick the ones you work with. Home leads with them.')).toBeVisible()
  await expect(page.getByRole('group', {name: 'On LiCode'}).locator('.topic-chip[aria-pressed]')).toHaveCount(8)
  await expect(page.locator('.topic-chip[aria-pressed="true"]')).toHaveCount(0)
  await expect(actions(page).getByRole('button', {name: 'Go to Home'})).toBeDisabled()
  await actions(page).getByRole('button', {name: 'Back'}).click()
  await expect(page).toHaveURL(/\/welcome\/github$/)
  await actions(page).getByRole('button', {name: 'Skip'}).click()

  const offered = await page.locator('.topic-chip').allTextContents()
  const pick = offered.find((label) => label === 'asyncio') ?? offered[0]
  await chip(page, pick).click()
  await actions(page).getByRole('button', {name: 'Go to Home'}).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByLabel('Your topics', {exact: true})).toHaveText(pick)
})

test('leaving the wizard part way brings it back at the next sign-in', async ({page}) => {
  const subject = person('later')
  await signInFromHomeWithGoogle(page, subject)
  await expect(page).toHaveURL(/\/welcome\/github$/)
  await page.goto('/archive')
  await page.getByRole('button', {name: `Account: ${subject}@example.test`}).click()
  await page.getByRole('menuitem', {name: 'Sign out'}).click()
  await page.getByRole('dialog').getByRole('button', {name: /^Sign out/}).click()
  await signInFromHomeWithGoogle(page, subject)
  await expect(page).toHaveURL(/\/welcome\/github$/)
})

test('Settings edits the topics Home leads with, and shows the save as done', async ({page}) => {
  const subject = person('settings')
  await page.goto('/settings/topics')
  await signIn(page, subject, 'plain')
  await expect(page).toHaveURL(/\/settings\/topics$/)
  const save = page.getByRole('button', {name: 'Save topics'})
  await expect(save).toBeDisabled()
  const first = (await page.locator('.topic-chip').first().textContent()) ?? ''
  await chip(page, first).click()
  await save.click()
  await expect(page.getByRole('button', {name: 'Saved'})).toBeDisabled()
  await page.reload()
  await expect(chip(page, first)).toHaveAttribute('aria-pressed', 'true')
  await page.goto('/')
  await expect(page.getByLabel('Your topics', {exact: true})).toHaveText(first)
})

test('a typed topic joins the list chosen, a typo offers the tag it most likely meant, and the save keeps both', async ({page}) => {
  const subject = person('typed')
  await page.goto('/settings/topics')
  await signIn(page, subject, 'plain')
  await expect(page).toHaveURL(/\/settings\/topics$/)
  const field = page.getByRole('textbox', {name: 'Topic to add'})
  await page.getByRole('button', {name: 'Add a topic'}).click()
  await field.fill('golang')
  await field.press('Enter')
  const added = group(page, 'Added by you')
  await expect(added.getByRole('button', {name: 'Go'})).toHaveAttribute('aria-pressed', 'true')

  await page.getByRole('button', {name: 'Add a topic'}).click()
  await field.fill('Not A Tag')
  await field.press('Enter')
  await expect(page.getByRole('alert')).toHaveText('Use letters, digits and hyphens, such as machine-learning.')
  await field.fill('kubernetez')
  await page.getByRole('button', {name: 'Add this topic'}).click()
  await expect(page.getByRole('status').filter({hasText: 'Did you mean'})).toHaveText('Did you mean Kubernetes?')
  await shot(page, 'settings-topics-suggestion')
  await page.getByRole('button', {name: 'Kubernetes'}).click()
  await expect(field).toHaveCount(0)
  await expect(added.getByRole('button', {name: 'Kubernetes'})).toHaveAttribute('aria-pressed', 'true')

  await page.getByRole('button', {name: 'Save topics'}).click()
  await expect(page.getByRole('button', {name: 'Saved'})).toBeDisabled()
  await page.reload()
  await expect(group(page, 'Added by you').locator('.topic-chip[aria-pressed="true"]')).toHaveText(['Go', 'Kubernetes'])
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
    await expect(page.getByRole('group', {name: 'On LiCode'}).locator('.topic-chip[aria-pressed]')).toHaveCount(8)
    await noSidewaysScroll(page)
    await expect(actions(page).getByRole('button', {name: 'Go to Home'})).toBeInViewport()
    await shot(page, `welcome-topics-${width}`)
  })
}
