import type {ReactNode} from 'react'
import {Button, IconButton, Stack, Text} from '@primer/react'
import {ArrowRightIcon, LockIcon, XIcon} from '@primer/octicons-react'
import {KeybindingHint} from '@primer/react/experimental'
import {ContextCards} from './ContextCards'
import {MachineFindings} from './MachineFindings'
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
  openedFindings: Set<string>
  reflection: ReactNode
  onDecide: (decision: Decision) => void
  onOpenFinding: (key: string) => void
  onCitedLinesChange: (lines: CitedLine[]) => void
  onToggleContext: (key: string) => void
  onReturnToReveal: () => void
}

type CallProps = Pick<
  Props,
  'locked' | 'submitting' | 'status' | 'showShortcutHint' | 'onDecide' | 'onReturnToReveal'
>

function citationLabel(line: CitedLine) {
  return `${line.path}:${line.line}`
}

function Call({locked, submitting, status, showShortcutHint, onDecide, onReturnToReveal}: CallProps) {
  if (locked) {
    return (
      <div className="railbox railbox--call">
        <Stack gap="condensed">
          <h2 className="rail-heading">
            <LockIcon size={12} /> Judgment locked
          </h2>
          <Text size="small">This call is recorded and cannot be changed.</Text>
          <Button block trailingVisual={ArrowRightIcon} onClick={onReturnToReveal}>
            Return to the reveal
          </Button>
        </Stack>
      </div>
    )
  }

  return (
    <div className="railbox railbox--call">
      <Stack gap="condensed">
        <h2 className="rail-heading">Your call</h2>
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
        {showShortcutHint && (
          <Text size="small" className="rail-muted">
            Keys 1, 2 and 3 make the call
          </Text>
        )}
        <p className="form-status" role="status">
          {status}
        </p>
      </Stack>
    </div>
  )
}

function Evidence({citedLines, locked, onCitedLinesChange}: Pick<Props, 'citedLines' | 'locked' | 'onCitedLinesChange'>) {
  if (citedLines.length === 0) return null
  return (
    <div className="railbox">
      <Stack gap="condensed">
        <h2 className="rail-heading">Evidence · {citedLines.length}</h2>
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
      </Stack>
    </div>
  )
}

export function ReviewRail(props: Props) {
  const {item, elapsed, locked, citedLines, contextCards, openedContexts, openedFindings} = props

  return (
    <Stack gap="normal">
      <Stack direction="horizontal" align="center" justify="space-between" gap="condensed">
        <span className="tag">{item.tier}</span>
        <span className="timer" aria-label={`Elapsed review time ${elapsed}`}>
          {elapsed}
        </span>
      </Stack>

      <MachineFindings
        findings={item.findings}
        silence={item.silence}
        opened={openedFindings}
        onOpen={props.onOpenFinding}
      />

      {props.reflection ?? <Call {...props} />}

      <Evidence citedLines={citedLines} locked={locked} onCitedLinesChange={props.onCitedLinesChange} />

      <ContextCards
        cards={contextCards}
        opened={openedContexts}
        locked={locked}
        onToggle={props.onToggleContext}
      />
    </Stack>
  )
}
