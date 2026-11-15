import {readFileSync} from 'node:fs'
import {type Page, type Request} from '@playwright/test'
import {expect, test} from './support'

const CANCELLATION = '/investigate/inference-request-cancellation'
const TENANT = '/investigate/tenant-profile-cache'
const BROWSER_LABEL = 'Observed in your browser · Pyodide 314.0.7 (CPython 3.14.2)'

interface Entry {
  case: string
  variant: string
  source: string
}

const FIDELITY: Entry[] = JSON.parse(readFileSync(new URL('./fidelity.json', import.meta.url), 'utf8'))
const REFUSES_TWICE = FIDELITY.find((entry) => entry.variant === 'refuses cancellation twice')!.source

function observation(page: Page) {
  return page.locator('#observation')
}

function checks(page: Page) {
  return page.locator('#checks')
}

async function open(page: Page, path: string) {
  await page.goto(path)
  await expect(page.getByRole('heading', {name: 'Your prediction'})).toBeVisible()
  await expect(page).toHaveURL(/investigation=[0-9a-f-]{36}/)
}

async function edit(page: Page, source: string) {
  await page.getByRole('button', {name: /^Edit /}).click()
  const editor = page.getByRole('textbox', {name: 'Edit the reviewed function'})
  await editor.fill(source)
  await page.getByRole('button', {name: /Save snapshot/}).click()
  await expect(editor).toHaveCount(0)
}

function runtimeRequests(page: Page) {
  const seen: Request[] = []
  page.on('request', (request) => {
    if (new URL(request.url()).pathname.startsWith('/runtime/')) seen.push(request)
  })
  return seen
}

function commandPosts(page: Page) {
  const seen: string[] = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/commands')) seen.push(request.postData() ?? '')
  })
  return seen
}

test('Home and case pages load no runtime, and Investigate starts loading it after it renders', async ({page}) => {
  const requests = runtimeRequests(page)
  await page.goto('/')
  await expect(page.getByRole('heading', {name: 'Make the call before you know how it ended.'})).toBeVisible()
  await page.goto('/cases/kubernetes-bounded-event-workers')
  await expect(page.getByRole('region', {name: 'Make your call'})).toBeVisible()
  await page.waitForLoadState('networkidle')
  expect(requests).toEqual([])

  await page.goto('/investigate')
  await expect(page.getByRole('heading', {name: 'Pending changes with no recorded outcome.'})).toBeVisible()
  await expect.poll(() => requests.map((request) => new URL(request.url()).pathname).sort()).toEqual([
    '/runtime/frame.html',
    '/runtime/pyodide/314.0.7/pyodide-lock.json',
    '/runtime/pyodide/314.0.7/pyodide.asm.mjs',
    '/runtime/pyodide/314.0.7/pyodide.asm.wasm',
    '/runtime/pyodide/314.0.7/pyodide.js',
    '/runtime/pyodide/314.0.7/python_stdlib.zip',
  ])
})

test('the runner is a sandboxed frame with no network, and every run is labelled as observed in the browser', async ({page}) => {
  const frameRequests: string[] = []
  page.on('request', (request) => {
    try {
      if (request.frame() !== page.mainFrame()) frameRequests.push(request.url())
    } catch {
      frameRequests.push(request.url())
    }
  })
  await open(page, TENANT)
  const frame = page.locator('iframe.runtime-frame')
  await expect(frame).toHaveAttribute('sandbox', 'allow-scripts')
  const document = await page.request.get('/runtime/frame.html')
  expect(document.headers()['content-security-policy']).toMatch(
    /^sandbox allow-scripts; default-src 'none'; script-src 'sha256-[A-Za-z0-9+/=]+' blob: 'wasm-unsafe-eval'; worker-src blob:; connect-src blob:;/,
  )
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await page.getByRole('button', {name: 'Run Two tenants, same user id'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Two tenants, same user id'})).toBeVisible()
  await expect(observation(page).locator('.provenance-chip')).toContainText(`${BROWSER_LABEL} · fresh`)
  await observation(page).getByText('Details', {exact: true}).click()
  await expect(observation(page)).toContainText('10 s wall clock, 16 KiB of stdout and 16 KiB of stderr')
  await expect(observation(page)).toContainText('It cannot prove your browser ran the script.')
  expect(frameRequests.filter((url) => !url.startsWith('blob:') && !url.endsWith('/runtime/frame.html'))).toEqual([])
})

test('Stop ends a run and records nothing, and the next run gets a fresh interpreter', async ({page}) => {
  const posts = commandPosts(page)
  await open(page, CANCELLATION)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await edit(page, REFUSES_TWICE)
  await page.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()
  await checks(page).getByRole('button', {name: 'Stop Cancel after the worker starts'}).click()
  await expect(checks(page)).toContainText('Stopped. Nothing was recorded.')
  await expect(observation(page)).toContainText('No check has run yet.')
  expect(posts.filter((body) => body.includes('"kind":"run"'))).toEqual([])
  await page.getByRole('button', {name: 'Run Normal completion'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Normal completion'})).toBeVisible()
})

test('a run that outlasts the wall clock is recorded as a harness failure', async ({page}) => {
  test.setTimeout(60_000)
  await open(page, CANCELLATION)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await edit(page, REFUSES_TWICE)
  const started = Date.now()
  await page.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Cancel after the worker starts'})).toBeVisible({timeout: 30_000})
  expect(Date.now() - started).toBeGreaterThanOrEqual(10_000)
  await expect(observation(page)).toContainText('The harness failed. The check did not exit within 10 s and was stopped.')
  await expect(observation(page).locator('.claim-status')).toHaveText('Unresolved')
})

test('a runtime that fails to load says so, and Retry prepares it again', async ({page}) => {
  let refused = 0
  await page.route('**/runtime/pyodide/314.0.7/pyodide.asm.wasm', async (route) => {
    refused += 1
    await route.abort()
  })
  await open(page, TENANT)
  await expect(checks(page)).toContainText('LiCode could not prepare Python.')
  expect(refused).toBe(1)
  await expect(page.getByRole('button', {name: 'Run One tenant asks twice'})).toBeDisabled()
  await page.unroute('**/runtime/pyodide/314.0.7/pyodide.asm.wasm')
  await checks(page).getByRole('button', {name: 'Retry'}).click()
  await expect(page.getByRole('button', {name: 'Run One tenant asks twice'})).toBeEnabled()
})

test('a runtime file that does not match its pinned digest is refused', async ({page}) => {
  await page.route('**/runtime/pyodide/314.0.7/pyodide.js', async (route) => {
    const response = await route.fetch()
    const body = await response.body()
    body[0] = body[0] ^ 1
    await route.fulfill({response, body})
  })
  await open(page, TENANT)
  await expect(checks(page)).toContainText('pyodide.js did not match its pinned digest. Reload the page to fetch it again.')
  await expect(page.locator('iframe.runtime-frame')).toHaveCount(0)
})

test('a browser without JavaScript Promise Integration is told plainly that checks cannot run in it', async ({page}) => {
  await page.addInitScript(() => {
    Reflect.deleteProperty(WebAssembly, 'Suspending')
  })
  const requests = runtimeRequests(page)
  await open(page, TENANT)
  await expect(checks(page)).toContainText('This browser cannot run them.')
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await expect(page.getByRole('button', {name: 'Run One tenant asks twice'})).toBeDisabled()
  expect(requests).toEqual([])
})

test('leaving the investigation while its run executes stops it and records nothing', async ({page}) => {
  const posts = commandPosts(page)
  await open(page, CANCELLATION)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await edit(page, REFUSES_TWICE)
  const investigation = page.url()
  await page.getByRole('button', {name: 'Run Cancel after the worker starts'}).click()
  await expect(checks(page).getByRole('button', {name: 'Stop Cancel after the worker starts'})).toBeVisible()
  await page.getByRole('link', {name: 'All investigations'}).click()
  await expect(page.getByRole('heading', {name: 'Pending changes with no recorded outcome.'})).toBeVisible()
  await page.goto(investigation)
  await expect(page.locator('#prediction')).toContainText('Skipped')
  await expect(observation(page)).toContainText('No check has run yet.')
  expect(posts.filter((body) => body.includes('"kind":"run"'))).toEqual([])
})

test('a kept check reproduces in the browser and says where', async ({page}) => {
  await open(page, TENANT)
  await page.getByRole('button', {name: 'Skip prediction'}).click()
  await page.getByRole('button', {name: 'Run Two tenants, same user id'}).click()
  await expect(observation(page).getByRole('heading', {name: 'Run 1 · Two tenants, same user id'})).toBeVisible()
  await observation(page).getByRole('button', {name: 'Keep this check'}).click()
  await observation(page).getByRole('link', {name: 'open the record →'}).click()
  await expect(page.getByText(`${BROWSER_LABEL} ·`)).toBeVisible()
  await page.getByRole('button', {name: 'Reproduce now'}).click()
  await expect(page.locator('.reproductions')).toContainText(
    'Reproduced the recorded observation. · in your browser · Pyodide 314.0.7 (CPython 3.14.2)',
  )
})
