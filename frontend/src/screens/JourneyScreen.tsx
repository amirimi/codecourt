import {Button, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon, CheckIcon} from '@primer/octicons-react'
import {useNavigate, useParams} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {ShareButton} from '../components/share/ShareButton'
import {journeyPage} from '../components/share/shareLink'
import {AfterJourney} from '../components/journey/AfterJourney'
import {InlineCode} from '../components/journey/InlineCode'
import {LanguageName} from '../components/journey/LanguageName'
import {ServiceFigure} from '../components/journey/ServiceFigure'
import {JourneyProgressLine} from '../components/journey/JourneyProgress'
import {caseCount} from '../components/journey/JourneyEntry'
import type {FollowingJourney, Journey, JourneyProgress, JourneyResponse, JourneyStep} from '../types'
import {useDocumentTitle} from '../pageTitle'

function stepNote(step: JourneyStep) {
  switch (step.state) {
    case 'done':
      return 'Done'
    case 'next':
      return 'Next'
  }
}

export function CaseRow({step}: {step: JourneyStep}) {
  return (
    <li className="journey-case" data-state={step.state}>
      <span className="journey-case-number" aria-hidden="true">
        {step.state === 'done' && <CheckIcon size={14} />}
        {step.state !== 'done' && step.position}
      </span>
      <div className="journey-case-text">
        <InternalLink to={step.url} className="journey-case-title">
          <InlineCode text={step.title} />
        </InternalLink>
        <span className="note">{step.topic}</span>
      </div>
      <span className="journey-case-state">{stepNote(step)}</span>
    </li>
  )
}

function Ahead({progress}: {progress: JourneyProgress}) {
  const navigate = useNavigate()
  const next = progress.next
  if (!next) return null
  let label = `Continue with case ${next.position}`
  if (progress.completed === 0) label = 'Start with case 1'
  return (
    <div className="journey-ahead">
      <JourneyProgressLine progress={progress} arriving={null} />
      <Button variant="primary" size="large" trailingVisual={ArrowRightIcon} onClick={() => navigate(next.url)}>
        {label}
      </Button>
    </div>
  )
}

function Finished({journey, progress, following}: {journey: Journey; progress: JourneyProgress; following: FollowingJourney | null}) {
  return (
    <section className="journey-finished" aria-labelledby="journey-finished-heading">
      <JourneyProgressLine progress={progress} arriving={null} />
      <h2 className="display display-large" id="journey-finished-heading">
        Journey complete.
      </h2>
      <Stack direction="horizontal" gap="normal" align="center" wrap="wrap">
        <AfterJourney following={following} size="large" />
        {following !== null && <span className="note">{following.destination}</span>}
      </Stack>
      <ShareButton
        page={journeyPage(journey.url, journey.title, progress.total, journey.language)}
        label="Share this journey"
        text="Share"
        look="default"
      />
    </section>
  )
}

export function JourneyScreen() {
  const {journeyKey = ''} = useParams()
  const {data, error, loading} = useApi<JourneyResponse>(`/api/journeys/${journeyKey}`)
  let title: string | null = null
  if (data) title = data.journey.page_title
  useDocumentTitle(title)
  if (loading) return <Loading label="Opening the journey" />
  if (error || !data) return <Failure error={error ?? new Error('This journey is unavailable.')} />
  const {journey, progress, following} = data

  return (
    <PublicationLayout width="large">
      <PageLayout.Content>
        <Stack gap="spacious" className="journey-page">
          <Stack as="header" gap="normal" className="journey-masthead">
            <p className="eyebrow">
              <LanguageName journey={journey} /> · {caseCount(progress.total)}
            </p>
            <h1 className="display display-hero">{journey.title}</h1>
            <p className="lede">{journey.destination}</p>
            <p className="note measure">{journey.introduction}</p>
          </Stack>
          {progress.finished && <Finished journey={journey} progress={progress} following={following} />}
          {!progress.finished && <Ahead progress={progress} />}
          {journey.service !== null && <ServiceFigure service={journey.service} />}
          <ol className="journey-cases" aria-label="Cases in this journey">
            {progress.steps.map((step) => (
              <CaseRow key={step.key} step={step} />
            ))}
          </ol>
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
