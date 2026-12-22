import {expect, interactive, test} from './support'

const nav = (page: import('@playwright/test').Page) => page.getByRole('navigation', {name: 'Primary navigation'})

test('the tab names each page as the app moves between them', async ({page}) => {
  await page.goto('/')
  await expect(page).toHaveTitle('CodeCourt · Code review practice on real open-source changes')
  await nav(page).getByRole('link', {name: 'Journeys'}).click()
  await expect(page).toHaveTitle('Code review exercises on real changes · CodeCourt')
  await page.goto('/items/django-message-header-parser')
  await expect(page).toHaveURL(/\/cases\/django-message-header-parser$/)
  await expect(page).toHaveTitle('Django PR 18424: headers with email.message.Message · CodeCourt')
  await page.goto('/cases/fire-and-forget-audit')
  await expect(page).toHaveTitle('asyncio create_task: returning before the audit write · CodeCourt')
  await page.getByRole('link', {name: 'Cancel cleanly'}).first().click()
  await expect(page).toHaveTitle('Cancel cleanly: reviewing asyncio cancellation · CodeCourt')
  await page.goto('/history')
  await expect(page).toHaveTitle('History · CodeCourt')
  await page.goto('/nowhere')
  await expect(page).toHaveTitle('Not found · CodeCourt')
  await page.goto('/journeys/cancel-cleanly/fire-and-forget-audit')
  await expect(page.getByRole('heading', {name: 'Nothing lives at this address.'})).toBeVisible()
  await expect(page).toHaveTitle('Not found · CodeCourt')
})

test('a page that fails to load keeps the title of the page before it', async ({page}) => {
  await page.goto('/')
  await interactive(page)
  await nav(page).getByRole('link', {name: 'Journeys'}).click()
  await expect(page).toHaveTitle('Code review exercises on real changes · CodeCourt')
  await page.route('**/api/journeys/cancel-cleanly', (route) => route.fulfill({status: 500, body: '{}'}))
  await page.evaluate(() => {
    window.history.pushState({}, '', '/journeys/cancel-cleanly')
    window.dispatchEvent(new PopStateEvent('popstate'))
  })
  await expect(page.getByRole('heading', {name: 'That view could not be loaded.'})).toBeVisible()
  await expect(page).toHaveTitle('Code review exercises on real changes · CodeCourt')
})
