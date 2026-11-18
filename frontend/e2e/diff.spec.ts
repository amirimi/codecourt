import {expect, test} from './support'

test('the diff keeps the enclosing signature in view above a change far below it', async ({page}) => {
  await page.goto('/cases/django-cache-sentinel-header')
  const diff = page.getByLabel('Diff for django/middleware/cache.py')
  await expect(diff.getByRole('cell', {name: 'def process_response(self, request, response):'}).first()).toBeVisible()
  await expect(diff.getByRole('cell', {name: 'if timeout and response.status_code == 200:'}).first()).toBeVisible()
  await expect(diff.getByRole('button', {name: /unchanged lines?/}).first()).toBeVisible()
})
