import {useEffect, useLayoutEffect, useRef, useState} from 'react'
import {Stack} from '@primer/react'
import {useParams} from 'react-router-dom'
import {requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {CaseIntro} from '../components/CaseIntro'
import {DiffView} from '../components/DiffView'
import {InternalLink} from '../components/InternalLink'
import {ReviewWorkspace} from '../components/ReviewWorkspace'
import {ViewTabs} from '../components/ViewTabs'
import {SignInDialog} from '../components/account/SignInDialog'
import {SourceView} from '../components/investigation/SourceView'
import {Illustration} from '../components/track/Illustration'
import {ChosenDirection, KeptCall, TrackCall} from '../components/track/TrackCall'
import {Unwind} from '../components/track/Unwind'
import {CHANGE_ICON, viewIcon} from '../components/track/pictographs'
import {useDiffLayout} from '../diffLayout'
import {useBelowView} from '../dock'
import {useSubmitFocus} from '../focus'
import {typingInto} from '../keys'
import {useIdentity} from '../identity/IdentityProvider'
import {trackEvent} from '../analytics'
import {recordStep} from '../interactions'
import {jumpTo, lineAnchor, viewLineAnchor} from '../jump'
import {swap, topsOf, unwindStart} from '../motion'
import {clearPreparedTrack, loadPreparedTrack, savePreparedTrack} from '../practice/preparedAnswer'
import type {CaseResponse, CitedLine, TrackAttempt, TrackProgress, UnwindCite, UnwindEvent} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

const CHANGE_VIEW = 'change'

interface Pending {
  id: string
  direction: string
}

interface PendingSwap {
  before: Map<HTMLElement, number>
  callTop: number
}

function stateOf(progress: TrackProgress, caseKey: string) {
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

function present(elements: Array<HTMLElement | null>) {
  return elements.filter((element): element is HTMLElement => element !== null)
}

/**
 * A track case: the change and its context, then the call under them. Keeping the call swaps Unwind into the code's
 * place and moves the code below it, in one motion. A finished case opens in that order with no motion.
 */
export function CaseScreen() {
  const {caseKey = ''} = useParams()
  const {me} = useIdentity()
  const guest = me.owner.kind === 'guest'
  const diffLayout = useDiffLayout()
  const {data, error, loading, setData} = useApi<CaseResponse>(`/api/cases/${caseKey}`)
  const trackKey = data?.track.key ?? ''
  let title: string | null = null
  if (data) title = titled(data.case.title)
  useDocumentTitle(title)
  const startedAt = useRef(performance.now())
  const restoredFor = useRef<string | null>(null)
  const pending = useRef<Pending | null>(null)
  const seenFor = useRef<string | null>(null)
  const swapping = useRef<PendingSwap | null>(null)
  const introRef = useRef<HTMLDivElement>(null)
  const codeRef = useRef<HTMLDivElement>(null)
  const callRef = useRef<HTMLDivElement>(null)
  const unwindRef = useRef<HTMLDivElement>(null)
  const codeEndRef = useRef<HTMLDivElement>(null)
  const [chosen, setChosen] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [openedViews, setOpenedViews] = useState<string[]>([])
  const [view, setView] = useState(CHANGE_VIEW)
  const [event, setEvent] = useState(0)
  const [stepCite, setStepCite] = useState<UnwindCite | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [signingIn, setSigningIn] = useState(false)
  const [status, setStatus] = useState('')
  const [arriving, setArriving] = useState<string | null>(null)
  const attempt = data?.attempt ?? null
  const answering = attempt === null
  const [focusSubmit, setFocusSubmit] = useSubmitFocus(guest, chosen !== null)
  const docked = useBelowView(codeEndRef, answering && data !== null)

  useEffect(() => {
    startedAt.current = performance.now()
    restoredFor.current = null
    pending.current = null
    seenFor.current = null
    swapping.current = null
    setChosen(null)
    setNote('')
    setOpenedViews([])
    setView(CHANGE_VIEW)
    setEvent(0)
    setStepCite(null)
    setStatus('')
    setArriving(null)
    setFocusSubmit(false)
  }, [caseKey])

  useEffect(() => {
    if (!data || restoredFor.current === caseKey) return
    restoredFor.current = caseKey
    recordStep('track_case_opened', caseKey, {track: trackKey})
    if (data.attempt) {
      clearPreparedTrack(caseKey)
      return
    }
    const prepared = loadPreparedTrack(caseKey)
    if (!prepared) return
    startedAt.current = performance.now() - prepared.elapsedMs
    setChosen(prepared.direction)
    setNote(prepared.note)
    setOpenedViews(prepared.openedViews)
    setFocusSubmit(prepared.direction !== null)
  }, [data, caseKey])

  useEffect(() => {
    if (!data || !answering || restoredFor.current !== caseKey) return
    savePreparedTrack(caseKey, {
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
    requestJson<{progress: TrackProgress}>(`/api/attempts/${attemptId}/seen`, {method: 'POST'})
      .then((response) => {
        setData({...data, attempt: {...attempt, seen: true}, progress: response.progress})
        if (!wasDone) setArriving(caseKey)
        if (response.progress.finished && !data.progress.finished) trackEvent({name: 'track-finished', track: trackKey})
      })
      .catch(() => {
        seenFor.current = null
      })
  }, [data, attempt])

  useLayoutEffect(() => {
    const due = swapping.current
    if (!due || !attempt) return
    swapping.current = null
    window.scrollTo({top: 0, behavior: 'instant'})
    const code = codeRef.current
    const entering = unwindRef.current
    if (code && entering) swap(due.before, {code, entering, enteringFrom: unwindStart(due.callTop)})
    document.getElementById('unwind-heading')?.focus({preventScroll: true})
  }, [attempt?.id])

  function choose(key: string) {
    if (chosen === key) return
    setChosen(key)
    recordStep('track_answer_chosen', caseKey, {track: trackKey, answer: key})
  }

  function openView(key: string) {
    setView(key)
    if (key === CHANGE_VIEW || openedViews.includes(key)) return
    if (answering) setOpenedViews((current) => [...current, key])
    recordStep('track_view_opened', caseKey, {track: trackKey, view: key})
  }

  function showCite(cite: UnwindCite) {
    switch (cite.kind) {
      case 'diff':
        jumpTo(setView, CHANGE_VIEW, lineAnchor(cite.path, cite.side, cite.line), true)
        return
      case 'view':
        jumpTo(setView, cite.view, viewLineAnchor(cite.view, cite.line), true)
        return
    }
  }

  function submissionId(direction: string) {
    if (pending.current?.direction === direction) return pending.current.id
    const next = {id: crypto.randomUUID(), direction}
    pending.current = next
    return next.id
  }

  function measureBeforeSwap() {
    const header = introRef.current?.closest<HTMLElement>('.workspace-header') ?? null
    const call = callRef.current
    swapping.current = {
      before: topsOf(present([header, codeRef.current, call])),
      callTop: call?.getBoundingClientRect().top ?? 0,
    }
  }

  async function submit() {
    if (!data || !answering || submitting || chosen === null) return
    if (guest) {
      recordStep('sign_in_prompted', caseKey)
      setSigningIn(true)
      return
    }
    setSubmitting(true)
    setStatus('Keeping your call…')
    try {
      const response = await requestJson<{attempt: TrackAttempt}>(`/api/cases/${caseKey}/attempts`, {
        method: 'POST',
        body: JSON.stringify({
          attempt_id: submissionId(chosen),
          direction: chosen,
          note: note.trim() || null,
          opened_views: openedViews,
          elapsed_ms: Math.round(performance.now() - startedAt.current),
        }),
      })
      pending.current = null
      clearPreparedTrack(caseKey)
      setStatus('')
      measureBeforeSwap()
      setEvent(0)
      setData({...data, attempt: response.attempt})
      trackEvent({name: 'answer', kind: 'track'})
    } catch (caught) {
      setStatus(errorMessage(caught, 'Your call could not be kept. Try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  useEffect(() => {
    function onKeyDown(keyEvent: KeyboardEvent) {
      if (!data || !answering) return
      if (keyEvent.key === 'Enter' && (keyEvent.ctrlKey || keyEvent.metaKey)) {
        keyEvent.preventDefault()
        void submit()
        return
      }
      if (keyEvent.altKey || keyEvent.ctrlKey || keyEvent.metaKey || typingInto(keyEvent.target)) return
      const direction = data.case.directions[Number(keyEvent.key) - 1]
      if (!direction) return
      keyEvent.preventDefault()
      choose(direction.key)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  if (loading) return <Loading label="Loading the case" />
  if (error || !data) return <Failure error={error ?? new Error('This case is unavailable.')} />
  const {track, case: trackCase, progress} = data
  const shown = attempt?.unwind.events[event]
  const cited = [...(shown?.cites ?? []), ...stepCites(stepCite)]
  const stepView = citedView(stepCite)

  let work = 'track-work'
  if (trackCase.illustration) work = `${work} track-work--illustrated`
  const code = (
    <div key="code" ref={codeRef} className="track-code">
      <div className={work}>
        <ViewTabs
          label="Change and context"
          idPrefix="track"
          active={view}
          onChange={openView}
          shortcuts
          tabs={[
            {
              key: CHANGE_VIEW,
              label: 'Change',
              icon: CHANGE_ICON,
              content: (
                <DiffView
                  patch={trackCase.patch}
                  language={trackCase.language}
                  repository={trackCase.repository}
                  additions={trackCase.additions}
                  deletions={trackCase.deletions}
                  fileCount={trackCase.file_count}
                  locked
                  selectedLines={diffLines(cited)}
                  diffLayout={diffLayout}
                />
              ),
            },
            ...trackCase.views.map((source) => ({
              key: source.key,
              label: source.label,
              icon: viewIcon(source.kind),
              marked: stepView === source.key && view !== source.key,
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
          ]}
        />
        {trackCase.illustration && (
          <Illustration
            label={trackCase.illustration.label}
            svg={trackCase.illustration.svg}
            scenes={trackCase.illustration.scenes}
            trackCase={trackCase}
            onShowCite={showCite}
            onStep={setStepCite}
          />
        )}
      </div>
      <div ref={codeEndRef} className="track-code-end" />
    </div>
  )
  const call = (
    <div key="call" ref={callRef} className="track-call-slot" data-docking={answering}>
      {answering && (
        <TrackCall
          trackCase={trackCase}
          total={progress.total}
          chosen={chosen}
          note={note}
          guest={guest}
          submitting={submitting}
          focusSubmit={focusSubmit}
          status={status}
          docked={docked}
          onChoose={choose}
          onNote={setNote}
          onSubmit={() => void submit()}
          onReveal={() => codeEndRef.current?.scrollIntoView({block: 'start'})}
        />
      )}
      {attempt && <KeptCall trackCase={trackCase} attempt={attempt} />}
    </div>
  )
  let blocks = [code, call]
  if (attempt) {
    blocks = [
      call,
      <div key="unwind" ref={unwindRef} className="track-unwind-slot">
        <Unwind
          track={track}
          trackCase={trackCase}
          attempt={attempt}
          progress={progress}
          arriving={arriving}
          event={event}
          onEvent={setEvent}
          onShowCite={showCite}
        />
      </div>,
      code,
    ]
  }

  return (
    <ReviewWorkspace
      layout={diffLayout.layout}
      railLabel="Answer this case"
      className="track-workspace"
      header={
        <div ref={introRef}>
          <Stack gap="condensed">
            <p className="track-breadcrumb">
              <InternalLink to={track.url}>{track.title}</InternalLink>
            </p>
            <CaseIntro introduction={trackCase.introduction} level="h1" />
          </Stack>
        </div>
      }
      code={
        <div className="track-column">
          {blocks}
          {signingIn && (
            <SignInDialog
              answer={<ChosenDirection trackCase={trackCase} chosen={chosen} />}
              onClose={() => setSigningIn(false)}
            />
          )}
        </div>
      }
    />
  )
}
