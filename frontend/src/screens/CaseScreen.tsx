import {useEffect, useMemo, useRef, useState, type ReactNode} from 'react'
import {ImageIcon, HistoryIcon} from '@primer/octicons-react'
import {useParams} from 'react-router-dom'
import {requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {TakeOver} from '../components/TakeOver'
import {DiffView, fileTallies} from '../components/DiffView'
import {ViewTabs, type ViewTab} from '../components/ViewTabs'
import {SignInDialog} from '../components/account/SignInDialog'
import {SourceView} from '../components/SourceView'
import {CaseHeader} from '../components/case/CaseHeader'
import {CaseRail, type RailStep, type RailView} from '../components/case/CaseRail'
import {UnwindPanel, unwindSteps} from '../components/case/UnwindPanel'
import {Illustration} from '../components/journey/Illustration'
import {ChosenDirection, JourneyCall, KeptLine} from '../components/journey/JourneyCall'
import {CHANGE_ICON, eventIcon, viewIcon} from '../components/journey/pictographs'
import {useDiffLayout, type DiffLayoutChoice} from '../diffLayout'
import {useSubmitFocus} from '../focus'
import {typingInto} from '../keys'
import {useIdentity} from '../identity/IdentityProvider'
import {journeyEvent} from '../analytics'
import {plainText} from '../inlineCode'
import {recordStep} from '../interactions'
import {bringIntoView, fileAnchor, jumpTo, lineAnchor, viewLineAnchor} from '../jump'
import {submissionPause} from '../motion'
import {clearPreparedJourney, loadPreparedJourney, savePreparedJourney} from '../practice/preparedAnswer'
import {useWide} from '../useNarrow'
import type {CaseResponse, CitedLine, JourneyAttempt, JourneyCase, JourneyProgress, JourneyStanding, UnwindCite} from '../types'
import {useDocumentTitle} from '../pageTitle'

const CHANGE_VIEW = 'change'
const DRAWING_VIEW = 'drawing'
const UNWIND_VIEW = 'unwind'

interface Pending {
  id: string
  direction: string
}

interface Panes {
  rail: boolean
  panel: boolean
  focus: boolean
}

function stateOf(progress: JourneyProgress, caseKey: string) {
  return progress.steps.find((step) => step.key === caseKey)?.state
}

function errorMessage(caught: unknown, fallback: string) {
  if (caught instanceof Error) return caught.message
  return fallback
}

function stepCites(cite: UnwindCite | null): UnwindCite[] {
  if (!cite) return []
  return [cite]
}

function citedView(cite: UnwindCite | null) {
  if (cite?.kind === 'view') return cite.view
  return null
}

function diffLines(cites: UnwindCite[]): CitedLine[] {
  return cites.flatMap((cite) => {
    switch (cite.kind) {
      case 'diff':
        return [{path: cite.path, side: cite.side, line: cite.line}]
      case 'view':
        return []
    }
  })
}

function viewLines(cites: UnwindCite[], view: string): number[] {
  return cites.flatMap((cite) => {
    switch (cite.kind) {
      case 'diff':
        return []
      case 'view':
        if (cite.view !== view) return []
        return [cite.line]
    }
  })
}

function railSteps(attempt: JourneyAttempt | null): RailStep[] {
  if (!attempt) return []
  return [
    {marker: '✓', label: 'Your call', icon: null},
    ...attempt.unwind.events.map((event, index) => {
      let icon: RailStep['icon'] = null
      if (event.kind) icon = eventIcon(event.kind)
      return {marker: String(index + 1), label: plainText(event.tab ?? event.title), icon}
    }),
  ]
}

function clamp(value: number, total: number) {
  return Math.min(Math.max(value, 0), total - 1)
}

interface CodeViews {
  journeyCase: JourneyCase
  cited: UnwindCite[]
  stepView: string | null
  pane: string
  drawingInCentre: boolean
  diffLayout: DiffLayoutChoice
  onShowCite: (cite: UnwindCite) => void
  onStep: (cite: UnwindCite) => void
}

/** The change, each context view, and the drawing when it sits in the centre, each as one pane. */
function codeViews({journeyCase, cited, stepView, pane, drawingInCentre, diffLayout, onShowCite, onStep}: CodeViews): ViewTab[] {
  const views: ViewTab[] = [
    {
      key: CHANGE_VIEW,
      label: 'Change',
      icon: CHANGE_ICON,
      content: (
        <DiffView
          patch={journeyCase.patch}
          language={journeyCase.language}
          repository={journeyCase.repository}
          additions={journeyCase.additions}
          deletions={journeyCase.deletions}
          fileCount={journeyCase.file_count}
          locked
          selectedLines={diffLines(cited)}
          diffLayout={diffLayout}
        />
      ),
    },
    ...journeyCase.views.map((source) => ({
      key: source.key,
      label: source.label,
      icon: viewIcon(source.kind),
      marked: stepView === source.key && pane !== source.key,
      content: (
        <SourceView
          source={source.source}
          language={source.language}
          label={source.path}
          anchor={(line) => viewLineAnchor(source.key, line)}
          marked={viewLines(cited, source.key)}
        />
      ),
    })),
  ]
  const illustration = journeyCase.illustration
  if (drawingInCentre && illustration) {
    views.push({
      key: DRAWING_VIEW,
      label: 'Drawing',
      icon: ImageIcon,
      content: (
        <Illustration
          label={illustration.label}
          svg={illustration.svg}
          scenes={illustration.scenes}
          journeyCase={journeyCase}
          onShowCite={onShowCite}
          onStep={onStep}
        />
      ),
    })
  }
  return views
}

function CentrePane({views, pane}: {views: ViewTab[]; pane: string}) {
  const shown = views.find((view) => view.key === pane) ?? views[0]
  return (
    <div role="tabpanel" id={`journey-panel-${shown.key}`} aria-labelledby={`journey-tab-${shown.key}`} className="case-centre-pane">
      {shown.content}
    </div>
  )
}

function railViews(views: ViewTab[]): RailView[] {
  return views.map((view) => ({key: view.key, label: view.label, icon: view.icon ?? CHANGE_ICON, marked: view.marked ?? false}))
}

/**
 * A journey case as a review workspace. The bar holds the title and Make your call. Below it the rail lists the code
 * views, the change fills the centre, and the drawing sits on the right. Once the call is kept, Unwind takes the right
 * panel one step at a time and the rail lists its steps. Narrow screens show the same panes as one row of tabs.
 */
export function CaseScreen() {
  const {caseKey = ''} = useParams()
  const {me} = useIdentity()
  const guest = me.owner.kind === 'guest'
  const diffLayout = useDiffLayout()
  const wide = useWide()
  const {data, error, loading, setData} = useApi<CaseResponse>(`/api/cases/${caseKey}`)
  const journeyKey = data?.journey.key ?? ''
  let title: string | null = null
  if (data) title = data.case.page_title
  useDocumentTitle(title)
  const startedAt = useRef(performance.now())
  const restoredFor = useRef<string | null>(null)
  const pending = useRef<Pending | null>(null)
  const seenFor = useRef<string | null>(null)
  const revealing = useRef(false)
  const practiceStarted = useRef(false)
  const [chosen, setChosen] = useState<string | null>(null)
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [openedViews, setOpenedViews] = useState<string[]>([])
  const [pane, setPane] = useState(CHANGE_VIEW)
  const [step, setStep] = useState(0)
  const [stepCite, setStepCite] = useState<UnwindCite | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [signingIn, setSigningIn] = useState(false)
  const [status, setStatus] = useState('')
  const [arriving, setArriving] = useState<string | null>(null)
  const [panes, setPanes] = useState<Panes>({rail: true, panel: true, focus: false})
  const attempt = data?.attempt ?? null
  const answering = attempt === null
  const [focusSubmit, setFocusSubmit] = useSubmitFocus(guest, chosen !== null)
  const files = useMemo(() => fileTallies(data?.case.patch ?? ''), [data?.case.patch])

  useEffect(() => {
    startedAt.current = performance.now()
    restoredFor.current = null
    pending.current = null
    seenFor.current = null
    revealing.current = false
    practiceStarted.current = false
    setChosen(null)
    setOpen(false)
    setNote('')
    setOpenedViews([])
    setPane(CHANGE_VIEW)
    setStep(0)
    setStepCite(null)
    setStatus('')
    setArriving(null)
    setFocusSubmit(false)
  }, [caseKey])

  useEffect(() => {
    if (!data || restoredFor.current === caseKey) return
    restoredFor.current = caseKey
    recordStep('journey_case_opened', caseKey, {journey: journeyKey})
    if (data.attempt) {
      clearPreparedJourney(caseKey)
      if (!wide) setPane(UNWIND_VIEW)
      return
    }
    const prepared = loadPreparedJourney(caseKey)
    if (!prepared) return
    startedAt.current = performance.now() - prepared.elapsedMs
    practiceStarted.current = prepared.direction !== null
    setChosen(prepared.direction)
    setNote(prepared.note)
    setOpenedViews(prepared.openedViews)
    setFocusSubmit(prepared.direction !== null)
  }, [data, caseKey])

  useEffect(() => {
    if (!data || !answering || restoredFor.current !== caseKey) return
    savePreparedJourney(caseKey, {
      direction: chosen,
      note,
      openedViews,
      elapsedMs: Math.round(performance.now() - startedAt.current),
    })
  }, [chosen, note, openedViews])

  useEffect(() => {
    if (!data || !attempt || attempt.seen) return
    if (seenFor.current === attempt.id) return
    const attemptId = attempt.id
    seenFor.current = attemptId
    const wasDone = stateOf(data.progress, caseKey) === 'done'
    requestJson<JourneyStanding>(`/api/attempts/${attemptId}/seen`, {method: 'POST'})
      .then((response) => {
        setData({...data, attempt: {...attempt, seen: true}, ...response})
        if (!wasDone) setArriving(caseKey)
        if (response.progress.finished && !data.progress.finished) journeyEvent({name: 'journey-finished', journey: journeyKey})
      })
      .catch(() => {
        seenFor.current = null
      })
  }, [data, attempt])

  useEffect(() => {
    if (focusSubmit && answering) setOpen(true)
  }, [focusSubmit])

  useEffect(() => {
    if (!revealing.current || !attempt) return
    revealing.current = false
    document.getElementById('comparison')?.focus()
  }, [attempt?.id])

  function choose(key: string) {
    if (chosen === key) return
    if (answering && !practiceStarted.current) {
      practiceStarted.current = true
      journeyEvent({name: 'practice-start'})
    }
    setChosen(key)
    recordStep('journey_answer_chosen', caseKey, {journey: journeyKey, answer: key})
  }

  function openView(key: string) {
    setPane(key)
    if (key === CHANGE_VIEW || key === DRAWING_VIEW || key === UNWIND_VIEW || openedViews.includes(key)) return
    if (answering) setOpenedViews((current) => [...current, key])
    recordStep('journey_view_opened', caseKey, {journey: journeyKey, view: key})
  }

  function openFile(path: string) {
    jumpTo(setPane, CHANGE_VIEW, fileAnchor(path))
  }

  function showStep(index: number) {
    setStep(index)
    if (!wide) {
      setPane(UNWIND_VIEW)
      return
    }
    setPanes((current) => ({...current, panel: true, focus: false}))
    const cite = attempt?.unwind.events[index - 1]?.cites.find((each) => each.kind === 'diff')
    if (cite?.kind !== 'diff') return
    setPane(CHANGE_VIEW)
    bringIntoView(lineAnchor(cite.path, cite.side, cite.line))
  }

  function showCite(cite: UnwindCite) {
    switch (cite.kind) {
      case 'diff':
        jumpTo(setPane, CHANGE_VIEW, lineAnchor(cite.path, cite.side, cite.line), true)
        return
      case 'view':
        jumpTo(setPane, cite.view, viewLineAnchor(cite.view, cite.line), true)
        return
    }
  }

  function submissionId(direction: string) {
    if (pending.current?.direction === direction) return pending.current.id
    const next = {id: crypto.randomUUID(), direction}
    pending.current = next
    return next.id
  }

  async function submit() {
    if (!data || !answering || submitting || chosen === null) return
    if (guest) {
      recordStep('sign_in_prompted', caseKey)
      setOpen(false)
      setSigningIn(true)
      return
    }
    setSubmitting(true)
    setStatus('Submitting your call…')
    try {
      const [response] = await Promise.all([submitCall(), submissionPause()])
      pending.current = null
      clearPreparedJourney(caseKey)
      setStatus('')
      setOpen(false)
      setStep(0)
      if (!wide) setPane(UNWIND_VIEW)
      revealing.current = true
      setData({...data, attempt: response.attempt})
      journeyEvent({name: 'answer', kind: 'journey'})
    } catch (caught) {
      setStatus(errorMessage(caught, 'Your call could not be submitted. Try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  function submitCall() {
    if (chosen === null) throw new Error('A call is submitted only once a direction is chosen.')
    return requestJson<{attempt: JourneyAttempt}>(`/api/cases/${caseKey}/attempts`, {
      method: 'POST',
      body: JSON.stringify({
        attempt_id: submissionId(chosen),
        direction: chosen,
        note: note.trim() || null,
        opened_views: openedViews,
        elapsed_ms: Math.round(performance.now() - startedAt.current),
      }),
    })
  }

  function onLetter(key: string, views: ViewTab[]) {
    switch (key) {
      case 'j':
      case 'k': {
        const move = key === 'j' ? 1 : -1
        if (attempt) {
          showStep(clamp(step + move, unwindSteps(attempt)))
          return true
        }
        const keys = views.map((view) => view.key)
        openView(keys[(keys.indexOf(pane) + move + keys.length) % keys.length])
        return true
      }
      case 'u':
        if (!diffLayout.splitAvailable) return false
        if (diffLayout.layout === 'split') diffLayout.choose('unified')
        else diffLayout.choose('split')
        return true
      case '[':
        if (!wide) return false
        setPanes((current) => ({...current, rail: !current.rail, focus: false}))
        return true
      case ']':
        if (!wide) return false
        setPanes((current) => ({...current, panel: !current.panel, focus: false}))
        return true
      case 'z':
        if (!wide) return false
        setPanes((current) => ({...current, focus: !current.focus}))
        return true
      default:
        return false
    }
  }

  const views = data
    ? codeViews({
        journeyCase: data.case,
        cited: [...(data.attempt?.unwind.events[step - 1]?.cites ?? []), ...stepCites(stepCite)],
        stepView: citedView(stepCite),
        pane,
        drawingInCentre: !wide || data.attempt !== null,
        diffLayout,
        onShowCite: showCite,
        onStep: setStepCite,
      })
    : []

  useEffect(() => {
    function onKeyDown(keyEvent: KeyboardEvent) {
      if (!data) return
      if (answering && keyEvent.key === 'Enter' && (keyEvent.ctrlKey || keyEvent.metaKey)) {
        keyEvent.preventDefault()
        void submit()
        return
      }
      if (keyEvent.altKey || keyEvent.ctrlKey || keyEvent.metaKey || typingInto(keyEvent.target)) return
      if (onLetter(keyEvent.key.toLowerCase(), views)) {
        keyEvent.preventDefault()
        return
      }
      if (!answering) return
      const direction = data.case.directions[Number(keyEvent.key) - 1]
      if (!direction) return
      keyEvent.preventDefault()
      setOpen(true)
      choose(direction.key)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  if (loading) return <Loading label="Loading the case" />
  if (error || !data) return <Failure error={error ?? new Error('This case is unavailable.')} />
  const {journey, case: journeyCase, progress, following} = data

  let action: ReactNode = (
    <JourneyCall
      journeyCase={journeyCase}
      chosen={chosen}
      note={note}
      guest={guest}
      open={open}
      submitting={submitting}
      focusSubmit={focusSubmit}
      status={status}
      onOpen={setOpen}
      onChoose={choose}
      onNote={setNote}
      onSubmit={() => void submit()}
    />
  )
  if (attempt) action = <KeptLine attempt={attempt} onShow={() => showStep(0)} />

  let unwind: ReactNode = null
  if (attempt) {
    unwind = (
      <UnwindPanel
        journey={journey}
        journeyCase={journeyCase}
        attempt={attempt}
        progress={progress}
        following={following}
        arriving={arriving}
        step={step}
        onStep={showStep}
        onShowCite={showCite}
      />
    )
  }

  let panel: ReactNode = unwind
  const illustration = journeyCase.illustration
  if (!attempt && illustration) {
    panel = (
      <Illustration
        label={illustration.label}
        svg={illustration.svg}
        scenes={illustration.scenes}
        journeyCase={journeyCase}
        onShowCite={showCite}
        onStep={setStepCite}
      />
    )
  }

  let body: ReactNode
  if (wide) {
    const showRail = panes.rail && !panes.focus
    const showPanel = panel !== null && panes.panel && !panes.focus
    body = (
      <div className="case-body" data-rail={showRail} data-panel={showPanel}>
        {showRail && (
          <CaseRail
            views={railViews(views)}
            active={pane}
            onView={openView}
            files={files}
            onFile={openFile}
            steps={railSteps(attempt)}
            step={step}
            onStep={showStep}
          />
        )}
        <div className="case-centre">
          <CentrePane views={views} pane={pane} />
        </div>
        {showPanel && (
          <aside className="case-panel" aria-label={attempt ? 'Unwind' : 'Drawing'}>
            {panel}
          </aside>
        )}
      </div>
    )
  } else {
    const tabs = [...views]
    if (unwind) tabs.push({key: UNWIND_VIEW, label: 'Unwind', icon: HistoryIcon, content: unwind})
    body = (
      <div className="case-body case-body--narrow">
        <ViewTabs label="Change and context" idPrefix="journey" active={pane} onChange={openView} tabs={tabs} />
      </div>
    )
  }

  return (
    <div className="case-workspace register-tool">
      <TakeOver />
      <CaseHeader journey={journey} journeyCase={journeyCase} total={progress.total} action={action} />
      {body}
      {signingIn && (
        <SignInDialog
          answer={<ChosenDirection journeyCase={journeyCase} chosen={chosen} />}
          onClose={() => setSigningIn(false)}
        />
      )}
    </div>
  )
}
