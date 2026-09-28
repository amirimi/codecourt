import {useEffect, useState} from 'react'
import {Button, Link, PageLayout, Stack, Text} from '@primer/react'
import {ArrowRightIcon, ChevronDownIcon, ChevronUpIcon, MarkGithubIcon, SyncIcon} from '@primer/octicons-react'
import {KeybindingHint} from '@primer/react/experimental'
import {useLocation, useNavigate, useParams} from 'react-router-dom'
import {ApiError, requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {DiffView} from '../components/DiffView'
import {CHANGE_VIEW, PracticeViews} from '../components/PracticeViews'
import {ManifestForm} from '../components/ManifestForm'
import {PublicationLayout} from '../components/PageShell'
import {ScopeNote} from '../components/ScopeNote'
import type {ContextCard, Decision, Diagnosis, MotifHistory, RevealResponse, Stats} from '../types'

const decisionOrder: Decision[] = ['merge', 'request_changes', 'need_context']

function Room({stats, refresh}: {stats: Stats; refresh: () => void}) {
  return (
    <div className="quiet">
      <Stack gap="condensed">
        <Stack direction="horizontal" justify="space-between" align="center" gap="condensed">
          <p className="eyebrow">The room · {stats.response_count} calls</p>
          <Button size="small" variant="invisible" leadingVisual={SyncIcon} onClick={refresh}>
            Refresh
          </Button>
        </Stack>
        <div>
          {decisionOrder.map((decision) => {
            const percentage = stats.percentages[decision]
            return (
              <div key={decision}>
                <p className="rowline">
                  <span>{stats.labels[decision]}</span>
                  <span>
                    {stats.enough_responses ? `${percentage}%` : `${stats.counts[decision]} calls`}
                  </span>
                </p>
                <div className="bar">
                  <i style={{width: stats.enough_responses ? `${percentage}%` : '0%'}} />
                </div>
              </div>
            )
          })}
        </div>
        {!stats.enough_responses && (
          <p className="note">
            Early sample: {stats.response_count}{' '}
            {stats.response_count === 1 ? 'response' : 'responses'}. Percentages appear at five.
          </p>
        )}
      </Stack>
    </div>
  )
}

function metSentence(history: MotifHistory) {
  if (history.observations <= 1) return 'first time you have met this'
  const blocked =
    history.surfaced === 0
      ? 'you merged every time'
      : `you blocked ${history.surfaced} of them`
  return `you have met this ${history.observations} times · ${blocked}`
}

function Reasoning({diagnosis}: {diagnosis: Diagnosis}) {
  return (
    <div className="quiet">
      <Stack gap="normal">
        <Stack gap="condensed">
          <p className="eyebrow">What you wrote before the reveal</p>
          <p className="lede">“{diagnosis.reason}”</p>
        </Stack>
        <Stack gap="condensed">
          <p className="eyebrow">Where that held, and where it did not</p>
          <p className="lede">
            {diagnosis.held} {diagnosis.missed}
            {diagnosis.finding_note ? ` ${diagnosis.finding_note}` : ''}
          </p>
        </Stack>
      </Stack>
    </div>
  )
}

function CleanCounterpart({data, stats}: {data: RevealResponse; stats: Stats}) {
  if (data.item.classification !== 'clean' || data.judgment.decision !== 'request_changes') return null
  const flagged = stats.enough_responses
    ? `${stats.percentages.request_changes}% of reviewers also flagged it.`
    : `${stats.counts.request_changes} ${stats.counts.request_changes === 1 ? 'reviewer' : 'reviewers'} also flagged it; percentages appear at five.`
  return <p className="note">This merged and caused no known problems. {flagged}</p>
}

export function RevealScreen() {
  const {slug = ''} = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const requestUrl = `/api/items/${slug}/reveal${location.search}`
  const {data, error, loading} = useApi<RevealResponse>(requestUrl)
  const [stats, setStats] = useState<Stats | null>(null)
  const [showManifest, setShowManifest] = useState(true)
  const [showDiff, setShowDiff] = useState(false)
  const [view, setView] = useState(CHANGE_VIEW)
  const [contexts, setContexts] = useState<Record<string, ContextCard | 'loading'>>({})

  async function openContext(key: string) {
    setView(key)
    if (key === CHANGE_VIEW || contexts[key]) return
    setContexts((current) => ({...current, [key]: 'loading'}))
    try {
      const card = await requestJson<ContextCard>(`/api/items/${slug}/context/${key}`)
      setContexts((current) => ({...current, [key]: card}))
    } catch {
      setContexts((current) => {
        const next = {...current}
        delete next[key]
        return next
      })
    }
  }

  useEffect(() => {
    if (data) {
      setStats(data.stats)
      setShowManifest(data.show_manifest_prompt)
    }
  }, [data])

  useEffect(() => {
    if (!(error instanceof ApiError) || error.status !== 409) return
    const detail = (error.payload as {detail?: {item_url?: string}}).detail
    if (detail?.item_url) navigate(detail.item_url, {replace: true})
  }, [error, navigate])

  async function refreshStats() {
    try {
      const next = await requestJson<Stats & {item: string}>(`/api/items/${slug}/stats`)
      setStats(next)
    } catch {
      // The initial database snapshot remains honest if a live refresh fails.
    }
  }

  useEffect(() => {
    const interval = window.setInterval(() => void refreshStats(), 5000)
    return () => window.clearInterval(interval)
  }, [slug])

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== 'Enter' || event.altKey || event.ctrlKey || event.metaKey) return
      if (
        event.target instanceof HTMLInputElement ||
        event.target instanceof HTMLTextAreaElement ||
        event.target instanceof HTMLButtonElement ||
        event.target instanceof HTMLAnchorElement
      )
        return
      event.preventDefault()
      if (data) navigate(data.carry_url)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  if (loading) return <Loading label="Opening the outcome" />
  if (error || !data || !stats) return <Failure error={error ?? new Error('This reveal is unavailable.')} />
  const {item, judgment} = data

  return (
    <PublicationLayout>
      <PageLayout.Content>
        <Stack gap="normal">
          <Stack gap="condensed">
            <ScopeNote scope={data.scope} />
            <p className="eyebrow">What actually happened</p>
          </Stack>

          <div className="collision">
            <p>You said: {judgment.decision_label}.</p>
            <p className="outcome">{item.outcome}</p>
          </div>

          <Stack gap="condensed">
            {judgment.confidence_label && (
              <Text size="small" className="body-muted">
                You rated yourself {judgment.confidence_label.toLowerCase()}.
              </Text>
            )}
            <CleanCounterpart data={data} stats={stats} />
          </Stack>

          {data.diagnosis && <Reasoning diagnosis={data.diagnosis} />}

          <div className="grid2">
            <Room stats={stats} refresh={() => void refreshStats()} />
            <div className="quiet">
              <Stack gap="condensed">
                <p className="eyebrow">Review motif</p>
                <h2 className="display display-medium">“{item.motif.name}”</h2>
                <p className="note">{item.explanation}</p>
                <p className="mono">{metSentence(data.motif_history)}</p>
              </Stack>
            </div>
          </div>

          {item.classification === 'unresolved' && (
            <div className="quiet">
              <Stack gap="condensed">
                <p className="eyebrow">Still argued both ways</p>
                <p className="note">
                  <strong>The case for it:</strong> {item.argument_for}
                </p>
                <p className="note">
                  <strong>The case against:</strong> {item.argument_against}
                </p>
              </Stack>
            </div>
          )}

          <section className="provenance-panel" aria-labelledby="provenance-heading">
            <Stack gap="condensed">
              <p className="eyebrow">Provenance</p>
              <h2 className="display display-medium" id="provenance-heading">
                Don't take the reveal on trust.
              </h2>
            </Stack>
            <Stack gap="none" justify="center">
              <Link href={item.commit_url} target="_blank" rel="noreferrer">
                <MarkGithubIcon size={12} /> {item.provenance_label} ↗
              </Link>
              <Link href={item.outcome_url} target="_blank" rel="noreferrer">
                <MarkGithubIcon size={12} /> {item.outcome_link_label} ↗
              </Link>
            </Stack>
          </section>

          <Stack gap="condensed">
            <Button
              alignContent="start"
              leadingVisual={showDiff ? ChevronUpIcon : ChevronDownIcon}
              onClick={() => setShowDiff((current) => !current)}
            >
              {showDiff ? 'Hide the change and context' : 'Read the change and its context again, with hindsight'}
            </Button>
            {showDiff && (
              <div className="tool-band">
                <PracticeViews
                  item={item}
                  view={view}
                  contexts={contexts}
                  onViewChange={(key) => void openContext(key)}
                  note="The change and the context you had before the call."
                  diff={
                    <DiffView
                      patch={item.patch}
                      language={item.language}
                      repository={item.repository}
                      additions={item.additions}
                      deletions={item.deletions}
                      fileCount={item.file_count}
                      citationEnabled
                      locked
                      selectedLines={judgment.selected_lines}
                    />
                  }
                />
              </div>
            )}
          </Stack>

          <hr className="rule" />

          <Stack direction="horizontal" justify="space-between" align="center" gap="normal" wrap="wrap">
            <Stack gap="none">
              <p className="eyebrow">Next</p>
              <p className="note">One minute in your own repository, then the next change.</p>
            </Stack>
            <Button
              id="carry-item"
              variant="primary"
              size="large"
              trailingVisual={ArrowRightIcon}
              onClick={() => navigate(data.carry_url)}
            >
              Take this to your own code <KeybindingHint keys="Enter" />
            </Button>
          </Stack>

          {showManifest && (
            <ManifestForm context="prompt" submitLabel="Use this stack" onDismissed={() => setShowManifest(false)} />
          )}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
