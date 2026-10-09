import {Button, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon, CheckIcon} from '@primer/octicons-react'
import {useNavigate, useParams} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {ShareButton} from '../components/share/ShareButton'
import {trackPage} from '../components/share/shareLink'
import {ServiceFigure} from '../components/track/ServiceFigure'
import {TrackProgressLine, resultLabel} from '../components/track/TrackProgress'
import type {Track, TrackProgress, TrackResponse, TrackStep} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

function stepNote(step: TrackStep) {
  switch (step.state) {
    case 'done':
      return 'Done'
    case 'next':
      return 'Next'
    case 'open':
      return ''
  }
}

function CaseRow({step}: {step: TrackStep}) {
  return (
    <li className="track-case" data-state={step.state}>
      <span className="track-case-number" aria-hidden="true">
        {step.state === 'done' && <CheckIcon size={14} />}
        {step.state !== 'done' && step.position}
      </span>
      <div className="track-case-text">
        <InternalLink to={step.url} className="track-case-title">
          {step.title}
        </InternalLink>
        <span className="note">{step.concept}</span>
      </div>
      <span className="track-case-state">{stepNote(step)}</span>
    </li>
  )
}

function Ahead({progress}: {progress: TrackProgress}) {
  const navigate = useNavigate()
  const next = progress.next
  if (!next) return null
  let label = `Continue with case ${next.position}`
  if (progress.completed === 0) label = 'Start with case 1'
  return (
    <div className="track-ahead">
      <TrackProgressLine progress={progress} arriving={null} />
      <Button variant="primary" size="large" trailingVisual={ArrowRightIcon} onClick={() => navigate(next.url)}>
        {label}
      </Button>
    </div>
  )
}

function Finished({track, progress}: {track: Track; progress: TrackProgress}) {
  const navigate = useNavigate()
  return (
    <section className="track-finished" aria-labelledby="track-finished-heading">
      <TrackProgressLine progress={progress} arriving={null} />
      <h2 className="display display-large" id="track-finished-heading">
        Track complete.
      </h2>
      <p className="track-finished-result">{resultLabel(progress)}.</p>
      <Stack direction="horizontal" gap="normal" align="center" wrap="wrap">
        <Button variant="primary" size="large" trailingVisual={ArrowRightIcon} onClick={() => navigate(track.next_step.url)}>
          {track.next_step.label}
        </Button>
        <span className="note">{track.next_step.note}</span>
      </Stack>
      <ShareButton
        page={trackPage(track.url, track.title, progress.total, track.language, progress.first_try_correct)}
        label="Share this track"
        text="Share"
        look="default"
      />
    </section>
  )
}

export function TrackScreen() {
  const {trackKey = ''} = useParams()
  const {data, error, loading} = useApi<TrackResponse>(`/api/tracks/${trackKey}`)
  let title: string | null = null
  if (data) title = titled(data.track.title)
  useDocumentTitle(title)
  if (loading) return <Loading label="Opening the track" />
  if (error || !data) return <Failure error={error ?? new Error('This track is unavailable.')} />
  const {track, progress} = data

  return (
    <PublicationLayout width="large">
      <PageLayout.Content>
        <Stack gap="spacious" className="track-page">
          <Stack as="header" gap="normal" className="track-masthead">
            <p className="eyebrow">
              Practice track · {track.language} · {progress.total} cases
            </p>
            <h1 className="display display-hero">{track.title}</h1>
            <p className="lede">{track.destination}</p>
            <p className="note measure">{track.introduction}</p>
          </Stack>
          {progress.finished && <Finished track={track} progress={progress} />}
          {!progress.finished && <Ahead progress={progress} />}
          <ServiceFigure track={track} />
          <ol className="track-cases" aria-label="Cases in this track">
            {progress.steps.map((step) => (
              <CaseRow key={step.key} step={step} />
            ))}
          </ol>
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
