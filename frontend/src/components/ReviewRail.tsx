import type {ReactNode} from 'react'
import {Button, IconButton, Label, Stack, Text} from '@primer/react'
import {ArrowRightIcon, LockIcon, XIcon} from '@primer/octicons-react'
import {KeybindingHint} from '@primer/react/experimental'
import {ContextCards} from './ContextCards'
import type {CitedLine, ContextCard, ContextCardMeta, Decision, ReviewItem} from '../types'

export const decisions: Array<{value: Decision; label: string; key: string}> = [
  {value: 'merge', label: 'Merge', key: '1'},
  {value: 'request_changes', label: 'Request changes', key: '2'},
  {value: 'need_context', label: 'Need more context', key: '3'},
]

interface Props {
  item: ReviewItem
  elapsed: string
  locked: boolean
  submitting: boolean
  status: string
  showShortcutHint: boolean
  citedLines: CitedLine[]
  contextCards: ContextCardMeta[]
  openedContexts: Record<string, ContextCard | 'loading'>
  reflection: ReactNode
  onDecide: (decision: Decision) => void
  onCitedLinesChange: (lines: CitedLine[]) => void
  onToggleContext: (key: string) => void
  onReturnToReveal: () => void
}

function citationLabel(line: CitedLine) {
  return `${line.path}:${line.line}`
}

function Judgment({locked, submitting, status, showShortcutHint, onDecide, onReturnToReveal}: Pick<Props, 'locked' | 'submitting' | 'status' | 'showShortcutHint' | 'onDecide' | 'onReturnToReveal'>) {
  if (locked) {
    return (
      <div className="rail-panel">
        <Stack gap="condensed">
          <h2 className="rail-heading"><LockIcon size={12} /> Judgment locked</h2>
          <Text size="small">This call is recorded and cannot be changed.</Text>
          <Button block trailingVisual={ArrowRightIcon} onClick={onReturnToReveal}>
            Return to the reveal
          </Button>
        </Stack>
      </div>
    )
  }

  return (
    <div className="rail-panel">
      <Stack gap="condensed">
        <h2 className="rail-heading">Your review</h2>
        <Stack gap="condensed">
          {decisions.map((choice) => (
            <Button
              key={choice.value}
              className="split-button"
              block
              alignContent="start"
              trailingVisual={<KeybindingHint keys={choice.key} />}
              disabled={submitting}
              onClick={() => onDecide(choice.value)}
            >
              {choice.label}
            </Button>
          ))}
        </Stack>
        {showShortcutHint && <Text size="small" className="rail-muted">Keys 1, 2 and 3 make the call</Text>}
        <p className="form-status" role="status">{status}</p>
      </Stack>
    </div>
  )
}

function Evidence({citedLines, locked, onCitedLinesChange}: Pick<Props, 'citedLines' | 'locked' | 'onCitedLinesChange'>) {
  return (
    <Stack gap="condensed" className="rail-section">
      <h2 className="rail-heading">Evidence</h2>
      {citedLines.length === 0 ? (
        <Text size="small" className="rail-muted">No lines cited yet</Text>
      ) : (
        <Stack gap="none">
          {citedLines.map((line) => (
            <Stack
              key={`${line.path}-${line.side}-${line.line}`}
              className="citation-row"
              direction="horizontal"
              align="center"
              justify="space-between"
              gap="condensed"
            >
              <span>{citationLabel(line)}</span>
              {!locked && (
                <IconButton
                  size="small"
                  variant="invisible"
                  icon={XIcon}
                  aria-label={`Remove the citation on ${citationLabel(line)}`}
                  onClick={() => onCitedLinesChange(citedLines.filter((candidate) => candidate !== line))}
                />
              )}
            </Stack>
          ))}
        </Stack>
      )}
    </Stack>
  )
}

export function ReviewRail(props: Props) {
  const {item, elapsed, locked, citedLines, contextCards, openedContexts, onToggleContext, onCitedLinesChange} = props

  return (
    <Stack gap="normal">
      <Stack direction="horizontal" align="center" justify="space-between" gap="condensed">
        <Label variant="secondary">{item.tier}</Label>
        <span className="timer" aria-label={`Elapsed review time ${elapsed}`}>{elapsed}</span>
      </Stack>

      <Stack gap="condensed" className="rail-section">
        <h2 className="rail-heading">Description</h2>
        <Text size="small">{item.purpose}</Text>
        {item.version_context && <Text size="small" className="meta-row">{item.version_context}</Text>}
      </Stack>

      <div className="rail-section">{props.reflection ?? <Judgment {...props} />}</div>
      <Evidence citedLines={citedLines} locked={locked} onCitedLinesChange={onCitedLinesChange} />
      <ContextCards cards={contextCards} opened={openedContexts} locked={locked} onToggle={onToggleContext} />
    </Stack>
  )
}
