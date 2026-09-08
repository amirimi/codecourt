import {Button, Stack} from '@primer/react'
import {ChevronDownIcon, ChevronUpIcon} from '@primer/octicons-react'
import type {ContextCard, ContextCardMeta} from '../types'

interface Props {
  cards: ContextCardMeta[]
  opened: Record<string, ContextCard | 'loading'>
  locked: boolean
  onToggle: (key: string) => void
}

export function ContextCards({cards, opened, locked, onToggle}: Props) {
  if (cards.length === 0) return null

  return (
    <div className="railbox">
      <Stack gap="condensed">
        <h2 className="rail-heading">Available now</h2>
        <Stack gap="none">
          {cards.map((meta) => {
            const card = opened[meta.key]
            const expanded = Boolean(card)
            return (
              <div className="context-card" key={meta.key}>
                <Button
                  className="split-button"
                  variant="invisible"
                  block
                  alignContent="start"
                  trailingVisual={expanded ? ChevronUpIcon : ChevronDownIcon}
                  aria-expanded={expanded}
                  disabled={locked}
                  onClick={() => onToggle(meta.key)}
                >
                  {meta.label}
                </Button>
                {card === 'loading' && <p className="context-body">Loading…</p>}
                {card && card !== 'loading' && <p className="context-body">{card.content}</p>}
              </div>
            )
          })}
        </Stack>
        <p className="note">Opening these is recorded. It is not penalised.</p>
      </Stack>
    </div>
  )
}
