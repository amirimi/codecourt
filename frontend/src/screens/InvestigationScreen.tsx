import {useEffect, useRef, useState} from 'react'
import {Button, PageHeader, Stack} from '@primer/react'
import {SyncIcon} from '@primer/octicons-react'
import {useParams, useSearchParams} from 'react-router-dom'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {CallPanel} from '../components/investigation/CallPanel'
import {ConflictBanner} from '../components/investigation/ConflictBanner'
import {ChecksPanel} from '../components/investigation/ChecksPanel'
import {CHANGE_VIEW, CodePane} from '../components/investigation/CodePane'
import {KeptPanel} from '../components/investigation/KeptPanel'
import {ObservationPanel} from '../components/investigation/ObservationPanel'
import {PredictionPanel, type Expectancy} from '../components/investigation/PredictionPanel'
import {QuestionCard} from '../components/investigation/QuestionCard'
import {ReviewWorkspace} from '../components/ReviewWorkspace'
import {SectionSwitcher} from '../components/investigation/SectionSwitcher'
import {holdFocus, jumpTo, revealElement} from '../jump'
import {nextStep, type NextStep, type NextTarget} from '../investigation/nextStep'
import {useDraft} from '../investigation/useDraft'
import {useIdentity} from '../identity/IdentityProvider'
import {useInvestigation} from '../investigation/useInvestigation'
import {useDiffLayout} from '../diffLayout'
import {useNarrow} from '../useNarrow'
import {useRuntime} from '../runtime/RuntimeProvider'
import type {Decision, InvestigationCommand} from '../types'
import type {CommandResult} from '../investigation/useInvestigation'
import {titled, useDocumentTitle} from '../pageTitle'

const targetIds: Record<NextTarget, string> = {
  prediction: 'prediction',
  checks: 'checks',
  observation: 'observation-heading',
  call: 'call',
  kept: 'kept',
}

function scrollBehavior(): ScrollBehavior {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return 'auto'
  return 'smooth'
}

function showView(selectView: (view: string) => void, view: string) {
  jumpTo(selectView, view, `code-panel-${view}`)
}

function NextLine({next, busy, onAction}: {next: NextStep; busy: boolean; onAction: () => void}) {
  return (
    <div className="next-step" role="status">
      <span className="rail-heading">Next</span>
      <p>{next.text}</p>
      {next.action ? (
        <Button size="small" variant="primary" disabled={busy} onClick={onAction}>
          {next.action.label}
        </Button>
      ) : (
        <Button size="small" variant="invisible" onClick={() => revealElement(targetIds[next.target])}>
          Show
        </Button>
      )}
    </div>
  )
}

export function InvestigationScreen() {
  const {caseKey = ''} = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedId = searchParams.get('investigation')
  const requestedRun = Number(searchParams.get('run')) || null
  const {data, error, loading, pending, freshRuns, conflict, send, runCheck: runInBrowser, stopRun, startOver, showCurrent} =
    useInvestigation(caseKey, requestedId)
  const runtime = useRuntime()
  const {me} = useIdentity()
  const investigationId = data?.investigation.id ?? null
  const draft = useDraft(me.owner.ref, investigationId, data?.investigation.current.source ?? null)
  const [view, setView] = useState(CHANGE_VIEW)
  const [editError, setEditError] = useState('')
  const [statuses, setStatuses] = useState<Record<string, string>>({})
  const observationHeading = useRef<HTMLHeadingElement>(null)
  const narrow = useNarrow()
  const diffLayout = useDiffLayout()
  let title: string | null = null
  if (data) title = titled(data.case.question)
  useDocumentTitle(title)

  useEffect(() => {
    if (data && requestedId === null) {
      setSearchParams({investigation: data.investigation.id}, {replace: true})
    }
  }, [data, requestedId])

  useEffect(() => {
    setStatuses({})
    setEditError('')
  }, [requestedId])

  function selectRun(forInvestigation: string, number: number | null) {
    const next: Record<string, string> = {investigation: forInvestigation}
    if (number !== null) next.run = String(number)
    setSearchParams(next, {replace: true})
  }

  function selectRunSeq(seq: number) {
    if (!data) return
    const run = data.investigation.runs.find((candidate) => candidate.seq === seq)
    selectRun(data.investigation.id, run?.number ?? null)
  }

  function say(area: string, message: string) {
    setStatuses((current) => ({...current, [area]: message}))
  }

  async function dispatch(area: string, command: InvestigationCommand): Promise<CommandResult> {
    say(area, '')
    const result = await send(command)
    if (result.applied && !result.ok) say(area, result.message)
    return result
  }

  function landed(result: CommandResult) {
    return result.ok && result.applied
  }

  async function predict(value: Expectancy) {
    const focus = holdFocus()
    if (landed(await dispatch('prediction', {kind: 'predict', ...value}))) focus.reveal('checks')
  }

  async function skip() {
    const focus = holdFocus()
    if (landed(await dispatch('prediction', {kind: 'skip_prediction'}))) focus.reveal('checks')
  }

  async function runCheck(check: string) {
    const focus = holdFocus()
    say('checks', 'Running in your browser…')
    const result = await runInBrowser(check, runtime.run)
    if (!result.applied) return
    if (!result.ok) {
      say('checks', result.message)
      return
    }
    say('checks', '')
    selectRun(result.response.investigation.id, null)
    window.requestAnimationFrame(() => {
      const heading = observationHeading.current
      if (!heading || focus.movedOn()) return
      heading.closest('section')?.scrollIntoView({block: 'start', behavior: scrollBehavior()})
      heading.focus({preventScroll: true})
    })
  }

  async function skipAndRun(check: string) {
    if (landed(await dispatch('checks', {kind: 'skip_prediction'}))) await runCheck(check)
  }

  async function saveEdit() {
    const submission = draft.submission()
    if (!submission) return
    setEditError('')
    const result = await send({kind: 'edit', source: submission.text})
    if (result.ok) {
      draft.saved(submission)
      if (result.applied) setEditError('')
      return
    }
    if (result.applied) setEditError(result.message)
  }

  async function restore() {
    if (!data) return
    await dispatch('checks', {kind: 'edit', source: data.case.proposed_source})
  }

  async function decide(decision: Decision, note: string | null) {
    const focus = holdFocus()
    const result = await dispatch('call', {kind: 'decide', decision, note})
    if (landed(result)) focus.reveal('call')
    return landed(result)
  }

  async function reopenFresh() {
    const result = await startOver()
    if (!result.ok) {
      if (result.applied) say('header', result.message)
      return
    }
    if (result.applied) {
      setStatuses({})
      setSearchParams({investigation: result.response.investigation.id})
    }
  }

  if (loading && !data) return <Loading label="Opening the investigation" />
  if (error || !data) return <Failure error={error ?? new Error('This investigation is unavailable.')} />

  const {case: investigationCase, investigation} = data
  const runs = investigation.runs
  const selected = runs.find((run) => run.number === requestedRun) ?? runs.at(-1) ?? null
  const next = nextStep(investigation, investigationCase)
  const pendingKind = pending?.kind ?? null
  const running = pending?.kind === 'run' ? pending.check : null

  function act() {
    const action = next.action
    if (!action) return
    if (action.kind === 'keep') {
      void dispatch('keep', {kind: 'keep', run: action.run})
      return
    }
    const last = investigation.decisions.at(-1)
    if (last) void decide(last.decision, null)
  }

  const reasoning = (
    <>
      <NextLine next={next} busy={pending !== null} onAction={act} />
      <PredictionPanel
        investigationCase={investigationCase}
        investigation={investigation}
        busy={pendingKind === 'predict' || pendingKind === 'revise' ? pendingKind : null}
        isNext={next.target === 'prediction'}
        status={statuses.prediction ?? ''}
        onPredict={(value) => void predict(value)}
        onSkip={() => void skip()}
        onRevise={async (value) => landed(await dispatch('prediction', {kind: 'revise', ...value}))}
      />
    </>
  )

  const call = (
    <CallPanel
      investigationCase={investigationCase}
      investigation={investigation}
      busy={pendingKind === 'decide'}
      isNext={next.target === 'call'}
      status={statuses.call ?? ''}
      onDecide={decide}
      onSelectRun={(seq) => {
        selectRunSeq(seq)
        revealElement('observation-heading')
      }}
      onShowView={(next) => showView(setView, next)}
    />
  )

  return (
    <ReviewWorkspace
      layout={diffLayout.layout}
      className="workbench"
      railLabel="Your reasoning"
      header={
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
                change · no recorded outcome · written for LiCode, not a real incident
              </span>
              <span className="note">
                {investigationCase.purpose} Investigation started{' '}
                {new Date(investigation.created_at).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'})}.{' '}
                <InternalLink to="/investigate">All investigations</InternalLink>
              </span>
              {statuses.header && (
                <span className="note" role="status">
                  {statuses.header}
                </span>
              )}
            </Stack>
          </PageHeader.Description>
        </PageHeader>
      }
      code={
        <>
          <Stack gap="normal">
            {conflict && <ConflictBanner conflict={conflict} onShowCurrent={showCurrent} />}
            <QuestionCard investigationCase={investigationCase} onShowView={(next) => showView(setView, next)} />
            {narrow && reasoning}
            <div id="section-code">
              <CodePane
                investigationCase={investigationCase}
                investigation={investigation}
                view={view}
                onViewChange={setView}
                draft={draft}
                editError={editError}
                saving={pendingKind === 'edit'}
                onEditSave={() => void saveEdit()}
                onRestore={() => void restore()}
                diffLayout={diffLayout}
              />
            </div>
            <div className="evidence" id="section-evidence">
              <ChecksPanel
                investigationCase={investigationCase}
                investigation={investigation}
                running={running}
                disabled={pending !== null}
                runtime={runtime.state}
                isNext={next.target === 'checks'}
                status={statuses.checks ?? ''}
                onRun={(check) => void runCheck(check)}
                onStop={stopRun}
                onRetry={runtime.retry}
                onSkipAndRun={(check) => void skipAndRun(check)}
                onPredictFirst={() => revealElement('prediction')}
                onSelectRun={(seq) => {
                  selectRunSeq(seq)
                  revealElement('observation-heading')
                }}
              />
              <ObservationPanel
                ref={observationHeading}
                investigationCase={investigationCase}
                investigation={investigation}
                run={selected}
                fresh={selected !== null && freshRuns.has(selected.id)}
                keeping={pendingKind === 'keep'}
                isNext={next.target === 'observation'}
                keepStatus={statuses.keep ?? ''}
                onSelectRun={selectRunSeq}
                onKeep={(seq) => void dispatch('keep', {kind: 'keep', run: seq})}
              />
            </div>
            {narrow && (
              <div id="section-call">
                <Stack gap="normal">
                  {call}
                  <KeptPanel investigationCase={investigationCase} investigation={investigation} />
                </Stack>
              </div>
            )}
          </Stack>
          {narrow && <SectionSwitcher />}
        </>
      }
      rail={
        !narrow && (
          <Stack gap="normal">
            {reasoning}
            {call}
            <KeptPanel investigationCase={investigationCase} investigation={investigation} />
          </Stack>
        )
      }
    />
  )
}
