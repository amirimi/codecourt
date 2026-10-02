import {readFileSync} from 'node:fs'
import {type Page} from '@playwright/test'
import {expect, test} from './support'

/**
 * Every entry in fidelity.json, produced by native CPython with `python -m tests.fidelity`, runs through the product
 * in Pyodide: saved as the code under review, run from the checks panel, and read back from the recorded run.
 * The recorded outcome must equal the native one, field for field.
 */

interface Entry {
  case: string
  variant: string
  check: string
  source: string
  native: {kind: 'completed'; versions: unknown} | {kind: 'timeout'}
}

interface RecordedRun {
  check: string
  outcome: {status: 'completed'; versions: unknown} | {status: 'harness_failure'; kind: string}
}

interface Loaded {
  case: {proposed_source: string; checks: Array<{key: string; label: string}>}
  investigation: {current: {source: string}; runs: RecordedRun[]}
}

const FIDELITY: Entry[] = JSON.parse(readFileSync(new URL('./fidelity.json', import.meta.url), 'utf8'))
const CASES = [...new Set(FIDELITY.map((entry) => entry.case))]

async function loaded(page: Page): Promise<Loaded> {
  const id = new URL(page.url()).searchParams.get('investigation')
  const response = await page.request.get(`/api/investigations/${id}`)
  expect(response.ok()).toBe(true)
  return response.json()
}

async function saveSource(page: Page, source: string) {
  await page.getByRole('button', {name: /^Edit /}).click()
  const editor = page.getByRole('textbox', {name: 'Edit the reviewed function'})
  await editor.fill(source)
  await page.getByRole('button', {name: /Save snapshot/}).click()
  await expect(editor).toHaveCount(0)
}

function recorded(run: RecordedRun) {
  if (run.outcome.status === 'completed') return {kind: 'completed', versions: run.outcome.versions}
  return {kind: run.outcome.kind}
}

for (const caseKey of CASES) {
  test(`${caseKey}: every native observation is what Pyodide records through the product`, async ({page}) => {
    const entries = FIDELITY.filter((entry) => entry.case === caseKey)
    test.setTimeout(entries.length * 20_000)
    await page.goto(`/investigate/${caseKey}`)
    await expect(page.getByRole('heading', {name: 'Your prediction'})).toBeVisible()
    await expect(page).toHaveURL(/investigation=[0-9a-f-]{36}/)
    await page.getByRole('button', {name: 'Skip prediction'}).click()
    await expect(page.locator('#prediction')).toContainText('Skipped')

    for (const entry of entries) {
      const before = await loaded(page)
      if (before.investigation.current.source !== entry.source) await saveSource(page, entry.source)
      const label = before.case.checks.find((check) => check.key === entry.check)!.label
      const number = before.investigation.runs.length + 1
      await page.getByRole('button', {name: `Run ${label}`}).click()
      await expect(page.locator('#observation').getByRole('heading', {name: `Run ${number} · ${label}`})).toBeVisible({
        timeout: 30_000,
      })
      const after = await loaded(page)
      const run = after.investigation.runs.at(-1)!
      expect(run.check, entry.variant).toBe(entry.check)
      expect(recorded(run), `${entry.variant} · ${entry.check}`).toEqual(entry.native)
    }
  })
}
