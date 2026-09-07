import {Button, Stack, Text} from '@primer/react'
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
    <Stack gap="condensed" className="rail-section">
      <Stack gap="none">
        <h2 className="rail-heading">Other artifacts</h2>
        <Text size="small" className="rail-muted">Not required to make your call</Text>
      </Stack>
      <Stack gap="condensed">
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
    </Stack>
  )
}
