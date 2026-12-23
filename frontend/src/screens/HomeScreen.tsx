import {LinkButton, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useApi} from '../api'
import {JourneyRow} from '../components/ActivityRow'
import {Failure, Loading} from '../components/AsyncState'
import {DiffView} from '../components/DiffView'
import {InternalLink} from '../components/InternalLink'
import {useInternalNavigation} from '../components/internalNavigation'
import {PublicationLayout} from '../components/PageShell'
import {ShareButton} from '../components/share/ShareButton'
import {sitePage} from '../components/share/shareLink'
import {InlineCode} from '../components/journey/InlineCode'
import {JourneyEntry} from '../components/journey/JourneyEntry'
import {YourTopics} from '../components/topics/YourTopics'
import type {DiffLayoutChoice} from '../diffLayout'
import type {HomeResponse, Specimen, TopicLabel} from '../types'
import {HOME_TITLE, useDocumentTitle} from '../pageTitle'

const PRACTICE = 'Code review practice on CodeCourt'
const PROPOSITION = 'AI writes the code. You still answer for it.'

const SPECIMEN_LAYOUT: DiffLayoutChoice = {layout: 'unified', splitAvailable: false, choose: () => undefined}

function specimenFacts(specimen: Specimen) {
  const {project, language, changed_lines: changed} = specimen.introduction
  return `${project} · ${language} · ${changed} changed lines`
}

/** What the page is, until the learner has chosen topics. Then the topics take the eyebrow's place. */
function Eyebrow({topics}: {topics: TopicLabel[]}) {
  if (topics.length > 0) return <YourTopics topics={topics} />
  return <p className="eyebrow">{PRACTICE}</p>
}

function SpecimenFigure({specimen}: {specimen: Specimen}) {
  return (
    <figure className="home-specimen" aria-labelledby="specimen-title">
      <figcaption>
        <p className="mono">{specimenFacts(specimen)}</p>
        <h2 className="home-specimen-question" id="specimen-title">
          <InlineCode text={specimen.introduction.heading} />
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
  const {specimen} = data
  const openSpecimen = useInternalNavigation(specimen.url)
  return (
    <section className="home-intro" aria-labelledby="home-title">
      <Stack as="header" gap="normal" className="home-masthead">
        <Eyebrow topics={data.topics} />
        <h1 className="display display-hero" id="home-title">
          {PROPOSITION}
        </h1>
        <p className="lede">
          Keep your judgment sharp on real pull requests in Python and Go. Read one, make your call, then see what happened. Free and open source.
        </p>
        <Stack gap="condensed" align="start">
          <LinkButton variant="primary" size="large" trailingVisual={ArrowRightIcon} href={specimen.url} onClick={openSpecimen}>
            Review this change
          </LinkButton>
          <p className="home-more">
            <InternalLink to="/journeys">All journeys</InternalLink> ·{' '}
            <InternalLink to="/python-code-review">Python exercises</InternalLink> ·{' '}
            <InternalLink to="/go-code-review">Go exercises</InternalLink> ·{' '}
            <InternalLink to="/how-to-practice-code-review">A worked example</InternalLink>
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
        <ShareButton page={sitePage()} label="Share CodeCourt" text="Share CodeCourt" look="invisible" />
      </div>
    </Stack>
  )
}

function Continue({data}: {data: HomeResponse}) {
  if (data.in_progress.length === 0) return null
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
      </ul>
    </section>
  )
}

export function HomeScreen() {
  const {data, error, loading} = useApi<HomeResponse>('/api/home')
  useDocumentTitle(HOME_TITLE)
  if (loading) return <Loading label="Opening your work" />
  if (error || !data) return <Failure error={error ?? new Error('Home is unavailable.')} />
  const newcomer = data.call_count === 0
  let journeyEmphasis: 'primary' | 'quiet' = 'primary'
  if (newcomer) journeyEmphasis = 'quiet'
  let masthead = <Returning topics={data.topics} />
  if (newcomer) masthead = <Introduction data={data} />

  return (
    <PublicationLayout width="xlarge">
      <PageLayout.Content>
        <Stack gap="spacious">
          {masthead}
          <Continue data={data} />
          <JourneyEntry summary={data.journey} emphasis={journeyEmphasis} others={data.other_journeys} />
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
