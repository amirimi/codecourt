import {useEffect, useState} from 'react'
import {Button, CounterLabel, Label, Link, ProgressBar, Stack} from '@primer/react'
import {ArrowRightIcon, MarkGithubIcon, SyncIcon} from '@primer/octicons-react'
import {KeybindingHint} from '@primer/react/experimental'
import {useLocation, useNavigate, useParams} from 'react-router-dom'
import {ApiError, requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {ManifestForm} from '../components/ManifestForm'
import {ScopeNote} from '../components/ScopeNote'
import type {Decision, RevealResponse, Stats} from '../types'

const decisionOrder: Decision[] = ['merge', 'request_changes', 'need_context']
const confidenceLabels = ['Low', 'Medium', 'High']

function Population({stats, refresh}: {stats: Stats; refresh: () => void}) {
  return (
    <section className="population-panel" aria-labelledby="population-heading">
      <header>
        <div>
          <p className="eyebrow">THE ROOM</p>
          <h2 id="population-heading">What other reviewers decided</h2>
        </div>
        <Button size="small" variant="invisible" leadingVisual={SyncIcon} onClick={refresh}>Refresh</Button>
      </header>
      <p className="population-summary">
        {stats.enough_responses
          ? `${stats.response_count} responses.`
          : `Early sample: ${stats.response_count} ${stats.response_count === 1 ? 'response' : 'responses'}. Percentages appear at five.`}
      </p>
      <div className="distribution-list">
        {decisionOrder.map((decision) => {
          const value = stats.enough_responses ? stats.percentages[decision] ?? 0 : stats.counts[decision]
          return (
            <div className="distribution-row" key={decision}>
              <div><span>{stats.labels[decision]}</span><strong>{stats.enough_responses ? `${value}%` : value}</strong></div>
              <ProgressBar aria-label={`${stats.labels[decision]} ${value}${stats.enough_responses ? ' percent' : ' responses'}`} progress={stats.enough_responses ? value : 0} />
            </div>
          )
        })}
      </div>
    </section>
  )
}

function CleanCounterpart({data, stats}: {data: RevealResponse; stats: Stats}) {
  if (data.item.classification !== 'clean' || data.judgment.decision !== 'request_changes') return null
  const flagged = stats.enough_responses
    ? `${stats.percentages.request_changes}% of reviewers also flagged it.`
    : `${stats.counts.request_changes} ${stats.counts.request_changes === 1 ? 'reviewer also flagged' : 'reviewers also flagged'} it; percentages appear at five.`
  return <p className="clean-counterpart">This merged and caused no known problems. {flagged}</p>
}

export function RevealScreen() {
  const {slug = ''} = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const requestUrl = `/api/items/${slug}/reveal${location.search}`
  const {data, error, loading} = useApi<RevealResponse>(requestUrl)
  const [stats, setStats] = useState<Stats | null>(null)
  const [showManifest, setShowManifest] = useState(true)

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
      if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement || event.target instanceof HTMLButtonElement || event.target instanceof HTMLAnchorElement) return
      event.preventDefault()
      if (data) navigate(data.next_url)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  })

  if (loading) return <Loading label="Opening the outcome" />
  if (error || !data || !stats) return <Failure error={error ?? new Error('This reveal is unavailable.')} />
  const {item, judgment} = data

  return (
    <main className="publication-page reveal-page">
      <ScopeNote scope={data.scope} />
      <header className="outcome-block">
        <p className="eyebrow">WHAT ACTUALLY HAPPENED</p>
        <div className="outcome-statement">
          <h1><span>You said:</span> {judgment.decision_label}.</h1>
          <h1>{item.outcome}</h1>
        </div>
        {judgment.confidence && <p className="outcome-meta">Confidence: <strong>{confidenceLabels[judgment.confidence - 1]}</strong></p>}
        <CleanCounterpart data={data} stats={stats} />
      </header>

      <Population stats={stats} refresh={() => void refreshStats()} />

      <section className="motif-panel">
        <p className="eyebrow">REVIEW MOTIF <CounterLabel>Tier {item.difficulty_tier}</CounterLabel></p>
        <h2>{item.motif}</h2>
        <p>{item.explanation}</p>
        {item.classification === 'unresolved' && (
          <div className="unresolved-arguments">
            <p><strong>The case for it:</strong> {item.argument_for}</p>
            <p><strong>The case against:</strong> {item.argument_against}</p>
          </div>
        )}
      </section>

      {judgment.reason && (
        <section className="reason-comparison" aria-labelledby="reason-heading">
          <div>
            <p className="eyebrow">YOUR REASON</p>
            <h2 id="reason-heading">“{judgment.reason}”</h2>
          </div>
          <div>
            <p className="eyebrow">THE MAINTAINER RECORD</p>
            <p>{item.comparison_note}</p>
          </div>
        </section>
      )}

      <section className="provenance-panel" aria-labelledby="provenance-heading">
        <div>
          <p className="eyebrow">PROVENANCE</p>
          <h2 id="provenance-heading">Don't take the reveal on trust.</h2>
          <p>Inspect the exact change, then verify the later record independently.</p>
        </div>
        <div className="provenance-links">
          <Stack gap="normal">
            <Link href={item.commit_url} target="_blank" rel="noreferrer"><MarkGithubIcon /> {item.provenance_label}</Link>
            <Link href={item.outcome_url} target="_blank" rel="noreferrer"><MarkGithubIcon /> {item.outcome_link_label}</Link>
          </Stack>
        </div>
      </section>

      <section className="reveal-next">
        <div>
          <p className="eyebrow">{data.next_item ? `NEXT · ${data.completed_items + 1}` : 'RUN COMPLETE'}</p>
          <h2>{data.next_item ? data.next_item.title : 'You’ve reached the end of this set.'}</h2>
          {data.next_item && <p>{data.next_item.repository}</p>}
        </div>
        <Button id="next-item" size="large" trailingVisual={ArrowRightIcon} onClick={() => navigate(data.next_url)}>
          {data.next_item ? 'Review next change' : 'Review the archive'} <KeybindingHint keys="Enter" />
        </Button>
      </section>

      {showManifest && (
        <ManifestForm context="prompt" submitLabel="Use this stack" onDismissed={() => setShowManifest(false)} />
      )}
    </main>
  )
}
