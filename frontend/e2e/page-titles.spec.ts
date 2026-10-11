import {expect, test} from './support'

const nav = (page: import('@playwright/test').Page) => page.getByRole('navigation', {name: 'Primary navigation'})

test('the tab names each page as the app moves between them', async ({page}) => {
  await page.goto('/')
  await expect(page).toHaveTitle("LiCode: don't rubber-stamp AI slop")
  await nav(page).getByRole('link', {name: 'Practice'}).click()
  await expect(page).toHaveTitle('Practice · LiCode')
  await page.goto('/items/django-message-header-parser')
  await expect(page).toHaveTitle('Should Django parse header parameters with the standard library? · LiCode')
  await nav(page).getByRole('link', {name: 'Investigate'}).click()
  await expect(page).toHaveTitle('Investigate · LiCode')
  await page.goto('/investigate/inference-request-cancellation')
  await expect(page).toHaveTitle('When the request is cancelled after its worker starts, is the worker cancelled too? · LiCode')
  await page.goto('/tracks/cancel-cleanly/fire-and-forget-audit')
  await expect(page).toHaveTitle('The answer now returns before audit.write completes. Is that safe? · LiCode')
  await page.getByRole('link', {name: 'Cancel cleanly'}).first().click()
  await expect(page).toHaveTitle('Cancel cleanly · LiCode')
  await nav(page).getByRole('link', {name: 'History'}).click()
  await expect(page).toHaveTitle('History · LiCode')
  await page.goto('/checks/0f8e7d6c-private-id')
  await expect(page).toHaveTitle('Kept check · LiCode')
  await page.goto('/nowhere')
  await expect(page).toHaveTitle('Not found · LiCode')
})

test('a page that fails to load keeps the title of the page before it', async ({page}) => {
  await page.goto('/')
  await nav(page).getByRole('link', {name: 'Practice'}).click()
  await expect(page).toHaveTitle('Practice · LiCode')
  await page.route('**/api/tracks/cancel-cleanly', (route) => route.fulfill({status: 500, body: '{}'}))
  await page.evaluate(() => {
    window.history.pushState({}, '', '/tracks/cancel-cleanly')
    window.dispatchEvent(new PopStateEvent('popstate'))
  })
  await expect(page.getByRole('heading', {name: 'That view could not be loaded.'})).toBeVisible()
  await expect(page).toHaveTitle('Practice · LiCode')
})
