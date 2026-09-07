import {useEffect, useState} from 'react'
import {Button, CounterLabel, Label, Link, PageLayout, ProgressBar, Stack, Text} from '@primer/react'
import {ArrowRightIcon, MarkGithubIcon, SyncIcon} from '@primer/octicons-react'
import {KeybindingHint} from '@primer/react/experimental'
import {useLocation, useNavigate, useParams} from 'react-router-dom'
import {ApiError, requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {DiffView} from '../components/DiffView'
import {ManifestForm} from '../components/ManifestForm'
import {ScopeNote} from '../components/ScopeNote'
import type {Decision, RevealResponse, Stats} from '../types'

const decisionOrder: Decision[] = ['merge', 'request_changes', 'need_context']
const confidenceLabels = ['Low', 'Medium', 'High']

function Population({stats, refresh}: {stats: Stats; refresh: () => void}) {
  return (
    <Stack as="section" gap="normal" aria-labelledby="population-heading">
      <Stack direction="horizontal" justify="space-between" align="start" gap="normal">
        <Stack gap="none">
          <p className="eyebrow">THE ROOM</p>
          <h2 className="display display-large" id="population-heading">What other reviewers decided</h2>
        </Stack>
        <Button size="small" variant="invisible" leadingVisual={SyncIcon} onClick={refresh}>Refresh</Button>
      </Stack>
      <p className="lede">
        {stats.enough_responses
          ? `${stats.response_count} responses.`
          : `Early sample: ${stats.response_count} ${stats.response_count === 1 ? 'response' : 'responses'}. Percentages appear at five.`}
      </p>
      <Stack gap="normal">
        {decisionOrder.map((decision) => {
          const value = stats.enough_responses ? stats.percentages[decision] ?? 0 : stats.counts[decision]
          return (
            <Stack key={decision} gap="none">
              <Stack direction="horizontal" justify="space-between" gap="condensed">
                <Text size="small">{stats.labels[decision]}</Text>
                <Text size="small" weight="semibold">{stats.enough_responses ? `${value}%` : value}</Text>
              </Stack>
              <ProgressBar
                bg="neutral.emphasis"
                aria-label={`${stats.labels[decision]} ${value}${stats.enough_responses ? ' percent' : ' responses'}`}
                progress={stats.enough_responses ? value : 0}
              />
            </Stack>
          )
        })}
      </Stack>
    </Stack>
  )
}

function CleanCounterpart({data, stats}: {data: RevealResponse; stats: Stats}) {
  if (data.item.classification !== 'clean' || data.judgment.decision !== 'request_changes') return null
  const flagged = stats.enough_responses
    ? `${stats.percentages.request_changes}% of reviewers also flagged it.`
    : `${stats.counts.request_changes} ${stats.counts.request_changes === 1 ? 'reviewer also flagged' : 'reviewers also flagged'} it; percentages appear at five.`
  return <p className="pull-quote measure">This merged and caused no known problems. {flagged}</p>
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
    <PageLayout containerWidth="large" padding="none" rowGap="normal" className="register-publication register-voice">
      <PageLayout.Content>
        <Stack gap="spacious">
          <Stack as="header" gap="normal" className="outcome-block">
            <ScopeNote scope={data.scope} />
            <p className="eyebrow">WHAT ACTUALLY HAPPENED</p>
            <div className="outcome-statement">
              <h1><span>You said:</span> {judgment.decision_label}.</h1>
              <h1>{item.outcome}</h1>
            </div>
            {judgment.confidence && (
              <Text size="small" className="body-muted">Confidence: {confidenceLabels[judgment.confidence - 1]}</Text>
            )}
            <CleanCounterpart data={data} stats={stats} />
          </Stack>

          <hr className="rule" />
          <Population stats={stats} refresh={() => void refreshStats()} />

          <hr className="rule" />
          <Stack as="section" gap="normal">
            <Stack direction="horizontal" align="center" gap="condensed">
              <p className="eyebrow">REVIEW MOTIF</p>
              <CounterLabel>Tier {item.difficulty_tier}</CounterLabel>
            </Stack>
            <h2 className="display display-large">{item.motif}</h2>
            <p className="lede measure">{item.explanation}</p>
            {item.classification === 'unresolved' && (
              <Stack gap="condensed" className="measure">
                <p className="lede"><strong>The case for it:</strong> {item.argument_for}</p>
                <p className="lede"><strong>The case against:</strong> {item.argument_against}</p>
              </Stack>
            )}
          </Stack>

          {judgment.reason && (
            <>
              <hr className="rule" />
              <section className="figure-pair" aria-labelledby="reason-heading">
                <Stack gap="condensed">
                  <p className="eyebrow">YOUR REASON</p>
                  <h2 className="display display-medium" id="reason-heading">“{judgment.reason}”</h2>
                </Stack>
                <Stack gap="condensed">
                  <p className="eyebrow">THE MAINTAINER RECORD</p>
                  <p className="lede">{item.comparison_note}</p>
                </Stack>
              </section>
            </>
          )}

          <hr className="rule" />
          <Stack as="section" gap="normal" aria-labelledby="diff-heading">
            <Stack gap="condensed">
              <p className="eyebrow">THE CHANGE, WITH HINDSIGHT</p>
              <h2 className="display display-medium" id="diff-heading">{item.title}</h2>
            </Stack>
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
          </Stack>

          <section className="provenance-panel figure-pair" aria-labelledby="provenance-heading">
            <Stack gap="condensed">
              <p className="eyebrow">PROVENANCE</p>
              <h2 className="display display-medium" id="provenance-heading">Don't take the reveal on trust.</h2>
              <p>Inspect the exact change, then verify the later record independently.</p>
            </Stack>
            <Stack gap="normal" justify="center">
              <Link href={item.commit_url} target="_blank" rel="noreferrer"><MarkGithubIcon /> {item.provenance_label}</Link>
              <Link href={item.outcome_url} target="_blank" rel="noreferrer"><MarkGithubIcon /> {item.outcome_link_label}</Link>
            </Stack>
          </section>

          <hr className="rule" />
          <Stack
            as="section"
            direction="horizontal"
            justify="space-between"
            align="center"
            gap="normal"
            wrap="wrap"
          >
            <Stack gap="condensed">
              <Stack direction="horizontal" align="center" gap="condensed">
                <p className="eyebrow">{data.next_item ? `NEXT · ${data.completed_items + 1}` : 'RUN COMPLETE'}</p>
                {data.next_item && <Label variant="secondary">{data.next_item.repository}</Label>}
              </Stack>
              <h2 className="display display-medium">
                {data.next_item ? data.next_item.title : 'You’ve reached the end of this set.'}
              </h2>
              {!data.next_item && <Text size="small" className="body-muted">Widen the filter to continue.</Text>}
            </Stack>
            <Button id="next-item" size="large" trailingVisual={ArrowRightIcon} onClick={() => navigate(data.next_url)}>
              {data.next_item ? 'Review next change' : 'Review the archive'} <KeybindingHint keys="Enter" />
            </Button>
          </Stack>

          {showManifest && (
            <ManifestForm context="prompt" submitLabel="Use this stack" onDismissed={() => setShowManifest(false)} />
          )}
        </Stack>
      </PageLayout.Content>
    </PageLayout>
  )
}
