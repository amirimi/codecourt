import {useRef, type KeyboardEvent} from 'react'
import {Button} from '@primer/react'
import {HistoryIcon, PencilIcon} from '@primer/octicons-react'
import {KeybindingHint} from '@primer/react/experimental'
import {DiffView} from '../DiffView'
import {SourceEditor} from './SourceEditor'
import {SourceView} from './SourceView'
import type {Investigation, InvestigationCase} from '../../types'

export const CHANGE_VIEW = 'change'

export function viewKeys(investigationCase: InvestigationCase) {
  return [CHANGE_VIEW, ...investigationCase.views.map((view) => view.key)]
}

interface Props {
  investigationCase: InvestigationCase
  investigation: Investigation
  view: string
  onViewChange: (view: string) => void
  editing: boolean
  draft: string
  editError: string
  saving: boolean
  onDraftChange: (draft: string) => void
  onEditStart: () => void
  onEditCancel: () => void
  onEditSave: () => void
  onRestore: () => void
}

function ViewContext({investigationCase, investigation, view, editing, saving, onEditStart, onRestore}: Props) {
  if (view !== CHANGE_VIEW) {
    const candidate = investigationCase.views.find((entry) => entry.key === view)
    return <span className="mono">{candidate?.path}</span>
  }
  const {current} = investigation
  return (
    <>
      <span className="snapshot-chip" title={`Snapshot ${current.snapshot}`}>
        {current.edited ? 'your edit' : 'proposed'} · {current.snapshot_short}
      </span>
      {!editing && current.edited && (
        <Button
          size="small"
          variant="invisible"
          leadingVisual={HistoryIcon}
          disabled={saving}
          aria-label="Restore proposed"
          onClick={onRestore}
        >
          Restore
        </Button>
      )}
      {!editing && (
        <Button size="small" leadingVisual={PencilIcon} aria-label={`Edit ${investigationCase.function}`} onClick={onEditStart}>
          Edit
        </Button>
      )}
    </>
  )
}

function ChangePanel(props: Props) {
  const {investigationCase, investigation, editing} = props
  if (editing) {
    return (
      <SourceEditor
          value={props.draft}
          error={props.editError}
          saving={props.saving}
          onChange={props.onDraftChange}
          onCancel={props.onEditCancel}
          onSave={props.onEditSave}
        />
    )
  }
  const change = investigation.change
  return (
    <>
      {change ? (
        <DiffView
          patch={change.patch}
          language={investigationCase.language}
          repository={investigationCase.repository}
          additions={change.additions}
          deletions={change.deletions}
          fileCount={change.file_count}
        />
      ) : (
        <p className="note code-empty">The code under review matches the comparison version exactly.</p>
      )}
    </>
  )
}

export function CodePane(props: Props) {
  const {investigationCase, view, onViewChange} = props
  const keys = viewKeys(investigationCase)
  const tabs = useRef<Array<HTMLButtonElement | null>>([])
  const labels: Record<string, string> = {[CHANGE_VIEW]: 'Change'}
  investigationCase.views.forEach((candidate) => {
    labels[candidate.key] = candidate.label
  })

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let next = index
    if (event.key === 'ArrowRight') next = (index + 1) % keys.length
    else if (event.key === 'ArrowLeft') next = (index - 1 + keys.length) % keys.length
    else if (event.key === 'Home') next = 0
    else if (event.key === 'End') next = keys.length - 1
    else return
    event.preventDefault()
    onViewChange(keys[next])
    tabs.current[next]?.focus()
  }

  return (
    <section className="code-pane" aria-label="Code and context">
      <div className="code-tabs-row">
        <div className="code-tabs" role="tablist" aria-label="Code views">
          {keys.map((key, index) => (
            <button
              key={key}
              ref={(element) => {
                tabs.current[index] = element
              }}
              type="button"
              role="tab"
              id={`code-tab-${key}`}
              aria-selected={view === key}
              aria-controls={`code-panel-${key}`}
              tabIndex={view === key ? 0 : -1}
              className={view === key ? 'code-tab on' : 'code-tab'}
              onClick={() => onViewChange(key)}
              onKeyDown={(event) => onTabKeyDown(event, index)}
            >
              {labels[key]}
            </button>
          ))}
        </div>
        <div className="code-tabs-context">
          <span className="code-tabs-hint" title="Switch view with [ and ]">
            <KeybindingHint keys="[" /> <KeybindingHint keys="]" />
          </span>
          <ViewContext {...props} />
        </div>
      </div>

      <div
        role="tabpanel"
        id={`code-panel-${CHANGE_VIEW}`}
        aria-labelledby={`code-tab-${CHANGE_VIEW}`}
        hidden={view !== CHANGE_VIEW}
        className="code-panel"
      >
        <ChangePanel {...props} />
      </div>
      {investigationCase.views.map((candidate) => (
        <div
          key={candidate.key}
          role="tabpanel"
          id={`code-panel-${candidate.key}`}
          aria-labelledby={`code-tab-${candidate.key}`}
          hidden={view !== candidate.key}
          className="code-panel"
        >
          <SourceView source={candidate.source} language={candidate.language} label={candidate.path} />
        </div>
      ))}
    </section>
  )
}
