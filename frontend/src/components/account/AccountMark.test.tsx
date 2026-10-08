import {fireEvent, render} from '@testing-library/react'
import {describe, expect, it, vi} from 'vitest'
import {AccountMark} from './AccountMark'

vi.mock('@primer/react', async () => {
  const React = await import('react')
  return {
    Avatar: ({size: _size, ...props}: Record<string, unknown>) => React.createElement('img', props),
  }
})

const PHOTO = 'https://photos.example.test/alice.png'

describe('the account mark', () => {
  it('shows the photo as a decorative image that sends no referrer', () => {
    const {container} = render(<AccountMark pictureUrl={PHOTO} />)
    const image = container.querySelector('img')
    expect(image).toHaveAttribute('src', PHOTO)
    expect(image).toHaveAttribute('alt', '')
    expect(image).toHaveAttribute('referrerpolicy', 'no-referrer')
  })

  it('shows the person icon when there is no photo', () => {
    const {container} = render(<AccountMark pictureUrl={null} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('svg')).not.toBeNull()
  })

  it('falls back to the person icon when the photo fails to load, and tries a new photo again', () => {
    const {container, rerender} = render(<AccountMark pictureUrl={PHOTO} />)
    fireEvent.error(container.querySelector('img')!)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('svg')).not.toBeNull()
    rerender(<AccountMark pictureUrl="https://photos.example.test/new.png" />)
    expect(container.querySelector('img')).toHaveAttribute('src', 'https://photos.example.test/new.png')
  })
})
