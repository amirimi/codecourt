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
})
