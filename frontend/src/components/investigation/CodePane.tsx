import {Button} from '@primer/react'
import {HistoryIcon, PencilIcon} from '@primer/octicons-react'
import {DiffView} from '../DiffView'
import {ViewTabs} from '../ViewTabs'
import {SourceEditor} from './SourceEditor'
import {SourceView} from './SourceView'
import type {DiffLayoutChoice} from '../../diffLayout'
import type {Draft} from '../../investigation/useDraft'
import type {Investigation, InvestigationCase} from '../../types'

export const CHANGE_VIEW = 'change'

interface Props {
  investigationCase: InvestigationCase
  investigation: Investigation
  view: string
  onViewChange: (view: string) => void
  draft: Draft
  editError: string
  saving: boolean
  onEditSave: () => void
  onRestore: () => void
  diffLayout: DiffLayoutChoice
}

function ChangeContext({investigationCase, investigation, draft, saving, onRestore}: Props) {
  const {current} = investigation
  return (
    <>
      <span className="snapshot-chip" title={`Snapshot ${current.snapshot}`}>
        {current.snapshot_label}
      </span>
      {!draft.editing && current.edited && (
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
      {!draft.editing && (
        <Button
          size="small"
          leadingVisual={PencilIcon}
          aria-label={`Edit ${investigationCase.function}`}
          onClick={() => draft.open(current.source)}
        >
          Edit
        </Button>
      )}
    </>
  )
}

function DraftBanner({draft}: {draft: Draft}) {
  if (draft.editing || !draft.stored) return null
  const at = new Date(draft.stored.savedAt).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})
  return (
    <div className="draft-banner" role="status">
      <p>
        <b>Unsaved draft from {at}.</b> It is not a snapshot and has not run. The code below is what runs.
      </p>
      <Button size="small" onClick={() => draft.resume()}>
        Continue editing
      </Button>
      <Button size="small" variant="invisible" onClick={() => draft.discard()}>
        Discard draft
      </Button>
    </div>
  )
}

function ChangePanel(props: Props) {
  const {investigationCase, investigation, draft} = props
  if (draft.editing) {
    return (
      <SourceEditor
        value={draft.text}
        error={props.editError}
        saving={props.saving}
        onChange={draft.change}
        onClose={draft.close}
        onDiscard={draft.discard}
        onSave={props.onEditSave}
      />
    )
  }
  const change = investigation.change
  return (
    <>
      <DraftBanner draft={draft} />
      {change ? (
        <DiffView
          patch={change.patch}
          language={investigationCase.language}
          repository={investigationCase.repository}
          additions={change.additions}
          deletions={change.deletions}
          fileCount={change.file_count}
          diffLayout={props.diffLayout}
        />
      ) : (
        <p className="note code-empty">The code under review matches the comparison version exactly.</p>
      )}
    </>
  )
}

export function CodePane(props: Props) {
  const {investigationCase, view, onViewChange} = props
  const context = view === CHANGE_VIEW
    ? <ChangeContext {...props} />
    : <span className="mono">{investigationCase.views.find((entry) => entry.key === view)?.path}</span>
  return (
    <ViewTabs
      label="Code and context"
      idPrefix="code"
      active={view}
      onChange={onViewChange}
      shortcuts
      context={context}
      tabs={[
        {key: CHANGE_VIEW, label: 'Change', content: <ChangePanel {...props} />},
        ...investigationCase.views.map((candidate) => ({
          key: candidate.key,
          label: candidate.label,
          content: <SourceView source={candidate.source} language={candidate.language} label={candidate.path} />,
        })),
      ]}
    />
  )
}
