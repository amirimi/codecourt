import {Button, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {InvestigationRow, JourneyRow} from '../components/ActivityRow'
import {Failure, Loading} from '../components/AsyncState'
import {DiffView} from '../components/DiffView'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {SiteFooter} from '../components/SiteFooter'
import {KeepWorkPrompt} from '../components/account/KeepWorkPrompt'
import {ShareButton} from '../components/share/ShareButton'
import {sitePage} from '../components/share/shareLink'
import {JourneyEntry} from '../components/journey/JourneyEntry'
import {YourTopics} from '../components/topics/YourTopics'
import type {DiffLayoutChoice} from '../diffLayout'
import type {HomeResponse, Specimen, TopicLabel} from '../types'
import {HOME_TITLE, useDocumentTitle} from '../pageTitle'

const AUDIENCE = 'For engineers who approve code, including code an AI wrote'
const PROPOSITION = 'Make the call before you know how it ended.'

const SPECIMEN_LAYOUT: DiffLayoutChoice = {layout: 'unified', splitAvailable: false, choose: () => undefined}

function specimenFacts(specimen: Specimen) {
  const {project, language, changed_lines: changed} = specimen.introduction
  return `${project} · ${language} · ${changed} changed lines`
}

/** Who the page is for, until the learner has chosen topics. Then the topics take the eyebrow's place. */
function Eyebrow({topics}: {topics: TopicLabel[]}) {
  if (topics.length > 0) return <YourTopics topics={topics} />
  return <p className="eyebrow">{AUDIENCE}</p>
}

function SpecimenFigure({specimen}: {specimen: Specimen}) {
  return (
    <figure className="home-specimen" aria-labelledby="specimen-title">
      <figcaption>
        <p className="mono">{specimenFacts(specimen)}</p>
        <h2 className="home-specimen-question" id="specimen-title">
          {specimen.introduction.heading}
        </h2>
      </figcaption>
      <div className="tool-band">
        <DiffView
          patch={specimen.patch}
          language={specimen.introduction.language}
          repository={specimen.introduction.project}
          additions={specimen.additions}
          deletions={specimen.deletions}
          fileCount={1}
          diffLayout={SPECIMEN_LAYOUT}
        />
      </div>
    </figure>
  )
}

function Introduction({data}: {data: HomeResponse}) {
  const navigate = useNavigate()
  const {specimen} = data
  return (
    <section className="home-intro" aria-labelledby="home-title">
      <Stack as="header" gap="normal" className="home-masthead">
        <Eyebrow topics={data.topics} />
        <h1 className="display display-hero" id="home-title">
          {PROPOSITION}
        </h1>
        <p className="lede">Read a real change, submit your answer, then see what happened.</p>
        <Stack gap="condensed" align="start">
          <Button variant="primary" size="large" trailingVisual={ArrowRightIcon} onClick={() => navigate(specimen.url)}>
            Review this change
          </Button>
          <p className="home-more">
            <InternalLink to="/journeys">All journeys</InternalLink>
          </p>
        </Stack>
      </Stack>
      <SpecimenFigure specimen={specimen} />
    </section>
  )
}

function Returning({topics}: {topics: TopicLabel[]}) {
  return (
    <Stack as="header" gap="condensed" className="home-masthead">
      <Eyebrow topics={topics} />
      <h1 className="display display-large">Your work is where you left it.</h1>
      <p className="lede">{PROPOSITION}</p>
      <div className="home-share">
        <ShareButton page={sitePage()} label="Share LiCode" text="Share LiCode" look="invisible" />
      </div>
    </Stack>
  )
}

function Continue({data}: {data: HomeResponse}) {
  if (data.continue.length === 0 && data.in_progress.length === 0) return null
  return (
    <section className="tool-surface" aria-labelledby="continue-heading">
      <header className="tool-surface-head">
        <h2 className="corpus-heading" id="continue-heading">
          Pick up where you left off
        </h2>
      </header>
      <ul className="activity-list">
        {data.in_progress.map((journey) => (
          <JourneyRow key={journey.key} journey={journey} />
        ))}
        {data.continue.map((entry) => (
          <InvestigationRow key={entry.id} summary={entry} action="Resume" />
        ))}
      </ul>
    </section>
  )
}

export function HomeScreen() {
  const {data, error, loading} = useApi<HomeResponse>('/api/home')
  useDocumentTitle(HOME_TITLE)
  if (loading) return <Loading label="Opening your work" />
  if (error || !data) return <Failure error={error ?? new Error('Home is unavailable.')} />
  const newcomer = data.investigation_count === 0 && data.call_count === 0
  let journeyEmphasis: 'primary' | 'quiet' = 'primary'
  if (newcomer) journeyEmphasis = 'quiet'
  let masthead = <Returning topics={data.topics} />
  if (newcomer) masthead = <Introduction data={data} />

  return (
    <PublicationLayout width="xlarge">
      <PageLayout.Content>
        <Stack gap="spacious">
          {masthead}
          <KeepWorkPrompt />
          <Continue data={data} />
          <JourneyEntry summary={data.journey} emphasis={journeyEmphasis} others={data.other_journeys} />
        </Stack>
      </PageLayout.Content>
      <SiteFooter />
    </PublicationLayout>
  )
}
