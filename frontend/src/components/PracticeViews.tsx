import type {ReactNode} from 'react'
import {Link} from '@primer/react'
import {LinkExternalIcon} from '@primer/octicons-react'
import {SourceView} from './investigation/SourceView'
import {ViewTabs} from './ViewTabs'
import type {ContextCard, ContextCardMeta} from '../types'

export const CHANGE_VIEW = 'change'

interface Props {
  item: {context_cards: ContextCardMeta[]}
  view: string
  contexts: Record<string, ContextCard | 'loading'>
  onViewChange: (key: string) => void
  diff: ReactNode
  note: string
}

function ContextBody({card}: {card: ContextCard | 'loading' | undefined}) {
  if (!card || card === 'loading') return <p className="note context-loading">Loading…</p>
  const lastLine = card.from_line + card.source.replace(/\n$/, '').split('\n').length - 1
  return (
    <div className="context-code">
      <Link className="context-source" href={card.lines_url} target="_blank" rel="noreferrer">
        {card.path}:{card.from_line}–{lastLine}
        <LinkExternalIcon size={12} aria-label="opens in a new tab" />
      </Link>
      <SourceView source={card.source} language={card.language} label={card.path} firstLine={card.from_line} />
    </div>
  )
}

/** The change and its context as tabs, the same structure an investigation uses, so switching never loses position. */
export function PracticeViews({item, view, contexts, onViewChange, diff, note}: Props) {
  return (
    <ViewTabs
      label="Change and context"
      idPrefix="practice"
      active={view}
      onChange={onViewChange}
      shortcuts
      context={<span className="note">{note}</span>}
      tabs={[
        {key: CHANGE_VIEW, label: 'Change', content: diff},
        ...item.context_cards.map((card) => ({
          key: card.key,
          label: card.label,
          content: <ContextBody card={contexts[card.key]} />,
        })),
      ]}
    />
  )
}
