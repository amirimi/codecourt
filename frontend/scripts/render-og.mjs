/**
 * Renders every link preview card and the site icons from source.
 *
 *   docker compose exec -T app python -m app.link_preview > /tmp/cards.json
 *   node scripts/render-og.mjs /tmp/cards.json
 *
 * Each card is laid out at 1200x630 and drawn at twice that density, 2400x1260, so text stays sharp on high-density
 * screens and after a platform recompresses it. It is written to public/og under the name the server computes, so a
 * changed card gets a new address. Images no card names any more are removed. The site card is drawn once more at the
 * 1280x640 GitHub asks for, as docs/assets/repository-preview.png. The icons and docs/assets/logo/symbol-512.png come
 * from public/favicon.svg.
 */
import {existsSync, readFileSync, readdirSync, unlinkSync, writeFileSync} from 'node:fs'
import {dirname, join} from 'node:path'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {chromium} from '@playwright/test'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const OUT = join(ROOT, 'public', 'og')
const TEMPLATE = pathToFileURL(join(ROOT, 'og', 'card.html')).href
const ICON = pathToFileURL(join(ROOT, 'public', 'favicon.svg')).href
const REPOSITORY_PREVIEW = join(ROOT, '..', 'docs', 'assets', 'repository-preview.png')
const DOMAIN = process.env.CODECOURT_CARD_DOMAIN ?? 'codecourt.org'
const LOGO_PNG = join(ROOT, '..', 'docs', 'assets', 'logo', 'symbol-512.png')
const SYSTEM_CHROME = '/usr/bin/google-chrome'

function launchOptions() {
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE) return {executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}
  if (existsSync(SYSTEM_CHROME)) return {executablePath: SYSTEM_CHROME}
  return {}
}

function icoFrom(png) {
  const header = Buffer.alloc(22)
  header.writeUInt16LE(0, 0)
  header.writeUInt16LE(1, 2)
  header.writeUInt16LE(1, 4)
  header.writeUInt8(32, 6)
  header.writeUInt8(32, 7)
  header.writeUInt16LE(1, 10)
  header.writeUInt16LE(32, 12)
  header.writeUInt32LE(png.length, 14)
  header.writeUInt32LE(22, 18)
  return Buffer.concat([header, png])
}

async function renderIcon(browser, size) {
  const page = await browser.newPage({viewport: {width: size, height: size}})
  await page.goto(ICON)
  const png = await page.screenshot({omitBackground: true})
  await page.close()
  return png
}

/** iOS rounds a home screen icon itself and paints a transparent corner black, so this one fills its square. */
async function renderAppleIcon(browser) {
  const page = await browser.newPage({viewport: {width: 180, height: 180}})
  await page.goto(ICON)
  await page.evaluate(() => document.querySelector('rect').removeAttribute('rx'))
  const png = await page.screenshot()
  await page.close()
  return png
}

async function drawCard(page, card, size) {
  await page.goto(TEMPLATE)
  await page.evaluate(([data, domain, name]) => window.renderCard(data, domain, name), [card, DOMAIN, size])
  await page.evaluate(() => document.fonts.ready)
}

async function renderRepositoryPreview(browser, card) {
  const page = await browser.newPage({viewport: {width: 1280, height: 640}})
  await drawCard(page, card, 'repository')
  await page.screenshot({path: REPOSITORY_PREVIEW})
  await page.close()
}

const cards = JSON.parse(readFileSync(process.argv[2], 'utf8'))
const browser = await chromium.launch(launchOptions())
const page = await browser.newPage({viewport: {width: 1200, height: 630}, deviceScaleFactor: 2})
for (const card of cards) {
  await drawCard(page, card, 'link')
  await page.screenshot({path: join(OUT, card.image_name)})
}
await renderRepositoryPreview(browser, cards.find((card) => card.image_name.startsWith('site-')))
writeFileSync(join(ROOT, 'public', 'apple-touch-icon.png'), await renderAppleIcon(browser))
writeFileSync(LOGO_PNG, await renderIcon(browser, 512))
writeFileSync(join(ROOT, 'public', 'favicon.ico'), icoFrom(await renderIcon(browser, 32)))
await browser.close()

const wanted = new Set(cards.map((card) => card.image_name))
for (const name of readdirSync(OUT)) {
  if (name.endsWith('.png') && !wanted.has(name)) unlinkSync(join(OUT, name))
}
console.log(`Rendered ${cards.length} cards and the icons.`)
