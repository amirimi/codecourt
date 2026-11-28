import {useRef, type KeyboardEvent, type ReactNode} from 'react'
import type {Icon} from '@primer/octicons-react'
import {Glyph} from '../journey/pictographs'
import type {FileTally} from '../DiffView'

export interface RailView {
  key: string
  label: string
  icon: Icon
  marked: boolean
}

export interface RailStep {
  marker: string
  label: string
  icon: Icon | null
}

interface Props {
  views: RailView[]
  active: string
  onView: (key: string) => void
  files: FileTally[]
  onFile: (path: string) => void
  steps: RailStep[]
  step: number
  onStep: (index: number) => void
}

const ARROWS: Record<string, number> = {ArrowDown: 1, ArrowUp: -1}

function Group({title, children}: {title: string; children: ReactNode}) {
  return (
    <div className="case-rail-group">
      <p className="case-rail-title">{title}</p>
      {children}
    </div>
  )
}

function Views({views, active, onView}: Pick<Props, 'views' | 'active' | 'onView'>) {
  const buttons = useRef<Array<HTMLButtonElement | null>>([])

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const step = ARROWS[event.key]
    if (step === undefined) return
    event.preventDefault()
    const next = (index + step + views.length) % views.length
    onView(views[next].key)
    buttons.current[next]?.focus()
  }

  return (
    <div className="case-rail-list" role="tablist" aria-label="Change and context" aria-orientation="vertical">
      {views.map((view, index) => (
        <button
          key={view.key}
          ref={(element) => {
            buttons.current[index] = element
          }}
          type="button"
          role="tab"
          id={`journey-tab-${view.key}`}
          aria-selected={active === view.key}
          aria-controls={`journey-panel-${view.key}`}
          tabIndex={active === view.key ? 0 : -1}
          className="case-rail-row"
          onClick={() => onView(view.key)}
          onKeyDown={(event) => onKeyDown(event, index)}
        >
          <view.icon size={16} aria-hidden="true" />
          <span className="case-rail-label">{view.label}</span>
          {view.marked && <span className="code-tab-mark" title="The current step cites this view" aria-hidden="true" />}
        </button>
      ))}
    </div>
  )
}

function Files({files, onFile}: Pick<Props, 'files' | 'onFile'>) {
  return (
    <ul className="case-rail-list">
      {files.map((file) => (
        <li key={file.path}>
          <button type="button" className="case-rail-row case-rail-file" title={file.path} onClick={() => onFile(file.path)}>
            <span className="case-rail-label">{file.path.split('/').pop()}</span>
            <span className="case-rail-tally">
              <b>+{file.additions}</b> <b>−{file.deletions}</b>
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

function Steps({steps, step, onStep}: Pick<Props, 'steps' | 'step' | 'onStep'>) {
  return (
    <ol className="case-rail-list" aria-label="Unwind steps">
      {steps.map((each, index) => (
        <li key={`${index}-${each.label}`}>
          <button
            type="button"
            className="case-rail-row case-rail-step"
            aria-current={index === step ? 'step' : undefined}
            onClick={() => onStep(index)}
          >
            <span className="case-rail-index" aria-hidden="true">
              {each.marker}
            </span>
            <span className="case-rail-label">{each.label}</span>
            {each.icon && <Glyph icon={each.icon} />}
          </button>
        </li>
      ))}
    </ol>
  )
}

/**
 * The case's index on the left: the code views, the files when there are several, and after the call the steps of
 * Unwind. Before the call it names nothing about the outcome.
 */
export function CaseRail(props: Props) {
  return (
    <nav className="case-rail" aria-label="Case">
      <Group title="Code">
        <Views views={props.views} active={props.active} onView={props.onView} />
      </Group>
      {props.files.length > 1 && (
        <Group title="Files">
          <Files files={props.files} onFile={props.onFile} />
        </Group>
      )}
      {props.steps.length > 0 && (
        <Group title="Unwind">
          <Steps steps={props.steps} step={props.step} onStep={props.onStep} />
        </Group>
      )}
    </nav>
  )
}
