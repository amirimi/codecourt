import type {ReactNode} from 'react'
import {CheckIcon} from '@primer/octicons-react'
import {InternalLink} from './InternalLink'
import type {ReviewCard} from '../types'

export function responseNote(count: number) {
  if (count === 0) return 'no responses yet'
  if (count === 1) return '1 response'
  return `${count} responses`
}

export function Tally({card}: {card: ReviewCard}) {
  return (
    <span className="tally">
      <b>+{card.additions}</b> <b>−{card.deletions}</b>
    </span>
  )
}

export function ChangeRow({card, note}: {card: ReviewCard; note?: string}) {
  return (
    <li className="corpus-row">
      <p className="corpus-title"><InternalLink to={card.url}>{card.title}</InternalLink></p>
      <p className="corpus-meta">
        {card.repository} · {card.language} · {card.tier} · {card.file_count}{' '}
        {card.file_count === 1 ? 'file' : 'files'} · {responseNote(card.response_count)}
        {note && ` · ${note}`}
      </p>
      <span className="corpus-numbers">
        <Tally card={card} />
        {card.reviewed && <span className="corpus-state"><CheckIcon size={12} /> Reviewed</span>}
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
