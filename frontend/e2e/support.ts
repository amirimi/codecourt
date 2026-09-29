import type {APIResponse, Page, Request, Route} from '@playwright/test'

type HoldPoint = 'request' | 'answer'

export interface Held {
  reached: Promise<void>
  deliver: () => Promise<void>
}

function signal() {
  let mark = () => {}
  const done = new Promise<void>((resolve) => {
    mark = resolve
  })
  return {done, mark}
}

function concluded(page: Page, request: Request) {
  return new Promise<void>((resolve) => {
    function end(candidate: Request) {
      if (candidate !== request) return
      page.off('requestfinished', end)
      page.off('requestfailed', end)
      resolve()
    }
    page.on('requestfinished', end)
    page.on('requestfailed', end)
  })
}

function frames(page: Page) {
  return page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
}

export async function hold(page: Page, url: RegExp | string, point: HoldPoint): Promise<Held> {
  const reached = signal()
  const released = signal()
  const settled = signal()
  let taken = false
  async function handler(route: Route) {
    if (taken) {
      await route.fallback()
      return
    }
    taken = true
    const ended = concluded(page, route.request())
    let answer: APIResponse | null = null
    if (point === 'answer') answer = await route.fetch()
    reached.mark()
    await released.done
    let delivered: Promise<void>
    if (answer === null) delivered = route.continue()
    else delivered = route.fulfill({response: answer})
    await delivered.catch(() => undefined)
    await ended
    settled.mark()
  }
  await page.route(url, handler)
  return {
    reached: reached.done,
    async deliver() {
      released.mark()
      await settled.done
      await page.unroute(url, handler)
      await frames(page)
    },
  }
}

