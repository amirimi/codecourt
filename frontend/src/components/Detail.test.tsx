import {fireEvent, render, screen} from '@testing-library/react'
import {FileIcon} from '@primer/octicons-react'
import {describe, expect, it} from 'vitest'
import {Detail} from './Detail'

describe('on-demand detail', () => {
  it('starts closed behind its one-word label and opens in place', () => {
    render(
      <Detail icon={FileIcon} label="Source">
        <p>Cut from the pull request's base.</p>
      </Detail>,
    )
    const details = screen.getByText('Source').closest('details')
    expect(details).not.toHaveAttribute('open')
    fireEvent.click(screen.getByText('Source'))
    expect(details).toHaveAttribute('open')
    expect(screen.getByText("Cut from the pull request's base.")).toBeVisible()
  })
})
