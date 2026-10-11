import {useEffect, useState} from 'react'
import {Button, IconButton, Stack} from '@primer/react'
import {ArrowRightIcon, GitCommitIcon, LinkExternalIcon, SyncIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {requestJson, useApi} from '../api'
import {recordStep} from '../interactions'
import {ManifestForm} from './ManifestForm'
import {ReportCase} from './ReportCase'
import {ShareIconButton} from './share/ShareIconButton'
import {challengePage} from './share/shareLink'
import type {Decision, MotifHistory, RevealResponse, Stats} from '../types'

const decisionOrder: Decision[] = ['merge', 'request_changes', 'need_context']

function Room({stats, refresh}: {stats: Stats; refresh: () => void}) {
  return (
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
          let shown = `${stats.counts[decision]} calls`
          let width = '0%'
          if (stats.enough_responses) {
            shown = `${percentage}%`
            width = `${percentage}%`
          }
          return (
            <div key={decision}>
              <p className="rowline">
                <span>{stats.labels[decision]}</span>
                <span>{shown}</span>
              </p>
              <div className="bar">
                <i style={{width}} />
              </div>
            </div>
          )
        })}
      </div>
      {!stats.enough_responses && (
        <p className="note">
          Early sample: {stats.response_count} {stats.response_count === 1 ? 'response' : 'responses'}. Percentages
          appear at five.
        </p>
      )}
    </Stack>
  )
}

function metSentence(history: MotifHistory) {
  if (history.observations <= 1) return 'The first time you have met this.'
  if (history.surfaced === 0) return `You have met this ${history.observations} times and merged every time.`
  return `You have met this ${history.observations} times and blocked ${history.surfaced} of them.`
}

function CleanCounterpart({data, stats}: {data: RevealResponse; stats: Stats}) {
  if (data.item.classification !== 'clean' || data.judgment.decision !== 'request_changes') return null
  let flagged = `${stats.percentages.request_changes}% of reviewers also flagged it.`
  if (!stats.enough_responses) {
    const reviewers = stats.counts.request_changes === 1 ? 'reviewer' : 'reviewers'
    flagged = `${stats.counts.request_changes} ${reviewers} also flagged it. Percentages appear at five.`
  }
  return <p className="note">This merged and caused no known problems. {flagged}</p>
}

/** What happened to the change, beside the code the person just judged, with the next step one click away. */
export function OutcomePanel({slug, search, question}: {slug: string; search: string; question: string}) {
  const navigate = useNavigate()
  const {data, error, loading} = useApi<RevealResponse>(`/api/items/${slug}/reveal${search}`)
  const [stats, setStats] = useState<Stats | null>(null)
  const [showManifest, setShowManifest] = useState(false)

  useEffect(() => {
    if (!data) return
    setStats(data.stats)
    setShowManifest(data.show_manifest_prompt)
  }, [data])

  useEffect(() => {
    recordStep('outcome_viewed', slug)
  }, [slug])

  async function refreshStats() {
    try {
      setStats(await requestJson<Stats>(`/api/items/${slug}/stats`))
    } catch {
      return
    }
  }

  if (loading) return <p className="note" role="status">Opening the outcome…</p>
  if (error || !data || !stats) {
    return <p className="form-status" role="status">{error?.message ?? 'The outcome is unavailable.'}</p>
  }
  const {item} = data

  return (
    <section className="railbox outcome-panel" aria-labelledby="outcome-heading">
      <Stack gap="normal">
        <Stack gap="condensed">
          <div className="result-heading">
            <h2 className="rail-heading" id="outcome-heading">
              What happened
            </h2>
            <div className="result-actions">
              <IconButton
                as="a"
                href={item.commit_url}
                target="_blank"
                rel="noreferrer"
                size="small"
                variant="invisible"
                icon={GitCommitIcon}
                aria-label={item.provenance_label}
              />
              <IconButton
                as="a"
                href={item.outcome_url}
                target="_blank"
                rel="noreferrer"
                size="small"
                variant="invisible"
                icon={LinkExternalIcon}
                aria-label={item.outcome_link_label}
              />
              <ShareIconButton page={challengePage(`/items/${slug}`, question)} label="Share this case" />
              <ReportCase target={{judgment_id: data.judgment.id}} initial={data.report} />
            </div>
          </div>
          <p className="outcome">{item.outcome}</p>
          {item.correction && <p className="note outcome-correction">{item.correction}</p>}
          <CleanCounterpart data={data} stats={stats} />
        </Stack>

        <Stack gap="condensed">
          <h3 className="outcome-why">Why · {item.motif.name}</h3>
          <p className="outcome-explanation">{item.explanation}</p>
          {data.diagnosis && (
            <p className="outcome-explanation">
              {data.diagnosis.held} {data.diagnosis.missed}
              {data.diagnosis.finding_note ? ` ${data.diagnosis.finding_note}` : ''}
            </p>
          )}
        </Stack>

        <Stack direction="horizontal" gap="condensed" wrap="wrap">
          <Button
            id="next-change"
            variant="primary"
            trailingVisual={ArrowRightIcon}
            onClick={() => {
              recordStep('next_case', slug)
              navigate(data.next_url)
            }}
          >
            {data.next_item ? 'Next change' : 'See the whole set'}
          </Button>
          <Button
            id="carry-item"
            onClick={() => {
              recordStep('carry_opened', slug)
              navigate(data.carry_url)
            }}
          >
            Try this in your own code
          </Button>
        </Stack>

        <details className="more-details">
          <summary>More about this change</summary>
          <Stack gap="normal">
            <Room stats={stats} refresh={() => void refreshStats()} />
            <p className="note">{metSentence(data.motif_history)}</p>
            {item.classification === 'unresolved' && (
              <Stack gap="condensed">
                <p className="eyebrow">Still argued both ways</p>
                <p className="note">
                  <strong>The case for it:</strong> {item.argument_for}
                </p>
                <p className="note">
                  <strong>The case against:</strong> {item.argument_against}
                </p>
              </Stack>
            )}
          </Stack>
        </details>

        {showManifest && (
          <ManifestForm context="prompt" submitLabel="Use this stack" onDismissed={() => setShowManifest(false)} />
        )}
      </Stack>
    </section>
  )
}
