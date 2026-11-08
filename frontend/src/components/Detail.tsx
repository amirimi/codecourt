import type {ReactNode} from 'react'
import {ChevronDownIcon, type Icon} from '@primer/octicons-react'

interface Props {
  icon: Icon
  label: string
  children: ReactNode
}

/**
 * Reference text a reader asks for: where something came from, how it was made, background, or help. It starts closed
 * behind a quiet one-word button and opens in place, pushing only what follows it down. Built on `<details>`, so the
 * keyboard and screen readers handle it with no script.
 */
export function Detail({icon: Shown, label, children}: Props) {
  return (
    <details className="detail">
      <summary className="detail-summary">
        <Shown size={14} aria-hidden="true" />
        <span>{label}</span>
        <ChevronDownIcon className="detail-chevron" size={14} aria-hidden="true" />
      </summary>
      <div className="detail-body">{children}</div>
    </details>
  )
}
