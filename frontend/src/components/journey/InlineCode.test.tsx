import {render} from '@testing-library/react'
import {describe, expect, it} from 'vitest'
import {InlineCode} from './InlineCode'

describe('inline code in authored copy', () => {
  it('renders backticked identifiers as code and leaves the rest as text', () => {
    const {container} = render(
      <p>
        <InlineCode text="`asyncio.shield` keeps the `worker` alive." />
      </p>,
    )
    expect([...container.querySelectorAll('code')].map((node) => node.textContent)).toEqual(['asyncio.shield', 'worker'])
    expect(container.textContent).toBe('asyncio.shield keeps the worker alive.')
  })

  it('renders double backticks as one piece of code', () => {
    const {container} = render(<InlineCode text="Warn if ``allowed_redirects`` is empty" />)
    expect([...container.querySelectorAll('code')].map((node) => node.textContent)).toEqual(['allowed_redirects'])
    expect(container.textContent).toBe('Warn if allowed_redirects is empty')
  })

  it('leaves a backtick without a partner as written', () => {
    const {container} = render(<InlineCode text="A lone ` mark" />)
    expect(container.querySelector('code')).toBeNull()
    expect(container.textContent).toBe('A lone ` mark')
  })
})
