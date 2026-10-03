import type {ReactNode} from 'react'
import {CheckIcon} from '@primer/octicons-react'
import {CaseIntro} from './CaseIntro'
import type {ReviewCard} from '../types'

export function ChangeRow({card, note}: {card: ReviewCard; note?: string}) {
  return (
    <li className="corpus-row">
      <CaseIntro introduction={card.introduction} level="h3" to={card.url} />
      <span className="corpus-numbers">
        {card.reviewed && <span className="corpus-state"><CheckIcon size={12} /> Reviewed</span>}
        {note && <span className="corpus-note">{note}</span>}
      </span>
    </li>
  )
}

interface Props {
  heading: string
  headingId: string
  action?: ReactNode
  children: ReactNode
}

export function ChangeList({heading, headingId, action, children}: Props) {
  return (
    <section className="tool-surface" aria-labelledby={headingId}>
      <header className="tool-surface-head">
        <h2 className="corpus-heading" id={headingId}>{heading}</h2>
        {action}
      </header>
      <ul className="corpus-list">{children}</ul>
    </section>
  )
}
