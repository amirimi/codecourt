import {useEffect, useRef, useState} from 'react'
import {Button, PageHeader, PageLayout, Stack} from '@primer/react'
import {SyncIcon} from '@primer/octicons-react'
import {useParams, useSearchParams} from 'react-router-dom'
import {Failure, Loading} from '../components/AsyncState'
import {CallPanel} from '../components/investigation/CallPanel'
import {ChecksPanel} from '../components/investigation/ChecksPanel'
import {CHANGE_VIEW, CodePane, viewKeys} from '../components/investigation/CodePane'
import {KeptPanel} from '../components/investigation/KeptPanel'
import {ObservationPanel} from '../components/investigation/ObservationPanel'
import {PredictionPanel, type Expectancy} from '../components/investigation/PredictionPanel'
import {QuestionCard} from '../components/investigation/QuestionCard'
import {nextStep, type NextTarget} from '../investigation/nextStep'
import {useInvestigation} from '../investigation/useInvestigation'
import {useNarrow} from '../investigation/useNarrow'
import type {CheckKey, Decision, InvestigationCommand} from '../types'

const targetIds: Record<NextTarget, string> = {
  prediction: 'prediction',
  checks: 'checks',
  observation: 'observation-heading',
  call: 'call',
  keep: 'keep-button',
  kept: 'kept',
}

function scrollBehavior(): ScrollBehavior {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return 'auto'
  return 'smooth'
}

function focusTarget(id: string) {
  window.requestAnimationFrame(() => {
    const element = document.getElementById(id)
    if (!element) return
    element.scrollIntoView({block: 'nearest', behavior: scrollBehavior()})
    element.focus({preventScroll: true})
  })
}

function typingInto(target: EventTarget | null) {
  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement
  )
}

export function InvestigationScreen() {
  const {caseKey = ''} = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const {data, error, loading, pending, freshRuns, send, startOver} = useInvestigation(
    caseKey,
    searchParams.get('investigation'),
  )
  const [view, setView] = useState(CHANGE_VIEW)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [editError, setEditError] = useState('')
  const [selectedSeq, setSelectedSeq] = useState<number | null>(null)
  const [statuses, setStatuses] = useState<Record<string, string>>({})
  const observationHeading = useRef<HTMLHeadingElement>(null)
  const narrow = useNarrow()

  function say(area: string, message: string) {
    setStatuses((current) => ({...current, [area]: message}))
  }

  async function dispatch(area: string, command: InvestigationCommand) {
    say(area, '')
    const result = await send(command)
    if (!result.ok) say(area, result.message)
    return result.ok
  }

  async function predict(value: Expectancy) {
    if (await dispatch('prediction', {kind: 'predict', ...value})) focusTarget('checks')
  }

  async function skip() {
    if (await dispatch('prediction', {kind: 'skip_prediction'})) focusTarget('checks')
  }

  async function runCheck(check: CheckKey) {
    say('checks', 'Running in a fresh interpreter…')
    if (await dispatch('checks', {kind: 'run', check})) {
      say('checks', '')
      setSelectedSeq(null)
      window.requestAnimationFrame(() => {
        const heading = observationHeading.current
        if (!heading) return
        heading.closest('section')?.scrollIntoView({block: 'nearest', behavior: scrollBehavior()})
        heading.focus({preventScroll: true})
      })
    }
  }

  async function skipAndRun(check: CheckKey) {
    if (await dispatch('checks', {kind: 'skip_prediction'})) await runCheck(check)
  }

  async function saveEdit() {
    setEditError('')
    const result = await send({kind: 'edit', source: draft})
    if (!result.ok) {
      setEditError(result.message)
      return
    }
    setEditing(false)
  }

  async function restore() {
    if (!data) return
    await dispatch('checks', {kind: 'edit', source: data.case.proposed_source})
  }

  async function reopenFresh() {
    const result = await startOver()
    if (result.ok) {
      setSelectedSeq(null)
      setEditing(false)
      setStatuses({})
      setSearchParams({}, {replace: true})
    }
  }

  useEffect(() => {
    if (!data) return
    const keys = viewKeys(data.case)
    function onKeyDown(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey || typingInto(event.target)) return
      if (event.key !== '[' && event.key !== ']') return
      event.preventDefault()
      const step = event.key === ']' ? 1 : -1
      setView((current) => keys[(keys.indexOf(current) + step + keys.length) % keys.length])
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [data])

  if (loading && !data) return <Loading label="Opening the change" />
  if (error || !data) return <Failure error={error ?? new Error('This investigation is unavailable.')} />

  const {case: investigationCase, investigation} = data
  const runs = investigation.runs
  const selected = runs.find((run) => run.seq === selectedSeq) ?? runs.at(-1) ?? null
  const next = nextStep(investigation)
  const pendingKind = pending?.kind ?? null
  const running = pending?.kind === 'run' ? pending.check : null

  const reasoning = (
    <>
          <div className="next-step" role="status">
            <span className="rail-heading">Next</span>
            <p>
              {next.text}{' '}
              <button type="button" className="link-button" onClick={() => focusTarget(targetIds[next.target])}>
                Go there
              </button>
            </p>
          </div>
          <PredictionPanel
            investigationCase={investigationCase}
            investigation={investigation}
            busy={pendingKind === 'predict' || pendingKind === 'revise' ? pendingKind : null}
            isNext={next.target === 'prediction'}
            onPredict={(value) => void predict(value)}
            onSkip={() => void skip()}
            onRevise={(value) => dispatch('prediction', {kind: 'revise', ...value})}
          />
          {statuses.prediction && (
            <p className="form-status" role="status">
              {statuses.prediction}
            </p>
          )}
    </>
  )

  return (
    <PageLayout
      containerWidth="full"
      padding="none"
      rowGap="normal"
      columnGap="normal"
      className="register-tool pane-sticky workbench"
    >
      <PageLayout.Header divider="line">
        <PageHeader>
          <PageHeader.TitleArea variant="large">
            <PageHeader.Title as="h1">{investigationCase.title}</PageHeader.Title>
          </PageHeader.TitleArea>
          <PageHeader.Actions>
            <Button size="small" variant="invisible" leadingVisual={SyncIcon} onClick={() => void reopenFresh()}>
              Start over
            </Button>
          </PageHeader.Actions>
          <PageHeader.Description>
            <Stack gap="none">
              <span className="mono" title={investigationCase.provenance_note}>
                <span className="tag">{investigationCase.provenance_label}</span> {investigationCase.repository} · pending
                change · no known outcome · written for LiCode, not a real incident
              </span>
              <span className="note">{investigationCase.purpose}</span>
            </Stack>
          </PageHeader.Description>
        </PageHeader>
      </PageLayout.Header>

      <PageLayout.Content width="full">
        <Stack gap="normal">
          <QuestionCard investigationCase={investigationCase} onShowView={setView} />
          {narrow && reasoning}
          <CodePane
            investigationCase={investigationCase}
            investigation={investigation}
            view={view}
            onViewChange={setView}
            editing={editing}
            draft={draft}
            editError={editError}
            saving={pendingKind === 'edit'}
            onDraftChange={setDraft}
            onEditStart={() => {
              setView(CHANGE_VIEW)
              setDraft(investigation.current.source)
              setEditError('')
              setEditing(true)
            }}
            onEditCancel={() => setEditing(false)}
            onEditSave={() => void saveEdit()}
            onRestore={() => void restore()}
          />
          <div className="evidence">
            <ChecksPanel
              investigationCase={investigationCase}
              investigation={investigation}
              running={running}
              disabled={pending !== null}
              isNext={next.target === 'checks'}
              status={statuses.checks ?? ''}
              onRun={(check) => void runCheck(check)}
              onSkipAndRun={(check) => void skipAndRun(check)}
              onPredictFirst={() => focusTarget('prediction')}
              onSelectRun={(seq) => {
                setSelectedSeq(seq)
                focusTarget('observation-heading')
              }}
            />
            <ObservationPanel
              ref={observationHeading}
              investigationCase={investigationCase}
              investigation={investigation}
              run={selected}
              fresh={selected !== null && freshRuns.has(selected.seq)}
              keeping={pendingKind === 'keep'}
              isNext={next.target === 'keep' || next.target === 'observation'}
              keepStatus={statuses.keep ?? ''}
              onSelectRun={setSelectedSeq}
              onKeep={(seq) => void dispatch('keep', {kind: 'keep', run: seq})}
            />
          </div>
        </Stack>
      </PageLayout.Content>

      <PageLayout.Pane
        position="end"
        width="large"
        sticky
        offsetHeader="var(--header-height)"
        divider="line"
        aria-label="Your investigation"
      >
        <Stack gap="normal">
          {!narrow && reasoning}
          <CallPanel
            investigationCase={investigationCase}
            investigation={investigation}
            busy={pendingKind === 'decide'}
            isNext={next.target === 'call'}
            status={statuses.call ?? ''}
            onDecide={(decision: Decision, note) => dispatch('call', {kind: 'decide', decision, note})}
            onSelectRun={(seq) => {
              setSelectedSeq(seq)
              focusTarget('observation-heading')
            }}
            onShowView={setView}
          />
          {investigation.kept.length > 0 && (
            <KeptPanel investigationCase={investigationCase} investigation={investigation} />
          )}
        </Stack>
      </PageLayout.Pane>
    </PageLayout>
  )
}
