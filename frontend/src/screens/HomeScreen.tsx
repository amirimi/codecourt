import {Button, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {InvestigationRow, PracticeResumeRow} from '../components/ActivityRow'
import {Failure, Loading} from '../components/AsyncState'
import {CaseIntro} from '../components/CaseIntro'
import {DiffView} from '../components/DiffView'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {KeepWorkPrompt} from '../components/account/KeepWorkPrompt'
import {ShareButton} from '../components/share/ShareButton'
import {sitePage} from '../components/share/shareLink'
import {TrackEntry} from '../components/track/TrackEntry'
import {YourTopics} from '../components/topics/YourTopics'
import type {DiffLayoutChoice} from '../diffLayout'
import type {CarryRecord, CaseEntry, HomeResponse, Specimen, TopicLabel} from '../types'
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
      <p className="note">The outcome stays hidden until you submit.</p>
    </figure>
  )
}

function Introduction({data}: {data: HomeResponse}) {
  const navigate = useNavigate()
  const {practice, specimen} = data
  return (
    <section className="home-intro" aria-labelledby="home-title">
      <Stack as="header" gap="normal" className="home-masthead">
        <Eyebrow topics={data.topics} />
        <h1 className="display display-hero" id="home-title">
          {PROPOSITION}
        </h1>
        <p className="lede">Read a real change, submit your answer, then see what happened.</p>
        <Stack gap="condensed" align="start">
          {practice.waiting && (
            <Button
              variant="primary"
              size="large"
              trailingVisual={ArrowRightIcon}
              onClick={() => navigate(practice.waiting!.url)}
            >
              Review this change
            </Button>
          )}
          <p className="home-more">
            <InternalLink to={practice.archive_url}>Browse all {practice.item_count}</InternalLink>
            {' · '}
            <InternalLink to="/investigate">Run checks instead</InternalLink>
          </p>
        </Stack>
      </Stack>
      {specimen && <SpecimenFigure specimen={specimen} />}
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

function carrySentence(carry: CarryRecord) {
  if (carry.outcome === 'found') return 'You went looking in your own code and found one.'
  if (carry.outcome === 'looked_nothing') return 'You went looking in your own code and found nothing there.'
  return 'You set it aside for later.'
}

function Continue({data}: {data: HomeResponse}) {
  if (data.continue.length === 0) return null
  return (
    <section className="tool-surface" aria-labelledby="continue-heading">
      <header className="tool-surface-head">
        <h2 className="corpus-heading" id="continue-heading">
          Pick up where you left off
        </h2>
      </header>
      <ul className="activity-list">
        {data.continue.map((entry) =>
          entry.kind === 'investigation' ? (
            <InvestigationRow key={entry.id} summary={entry} action="Resume" />
          ) : (
            <PracticeResumeRow key={entry.slug} entry={entry} />
          ),
        )}
      </ul>
    </section>
  )
}

function PracticeEntry({data}: {data: HomeResponse}) {
  const navigate = useNavigate()
  const {practice} = data
  const waiting = practice.waiting
  return (
    <div className="quiet entry-card">
      <Stack gap="condensed">
        <p className="eyebrow">Practice · historical changes</p>
        <h2 className="display display-medium">Make a call, then read what actually happened.</h2>
        {waiting && (
          <div className="entry-next">
            <CaseIntro introduction={waiting.introduction} level="h3" />
            <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
              <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(waiting.url)}>
                Open the change
              </Button>
              <InternalLink to={practice.archive_url}>Browse all {practice.item_count}</InternalLink>
            </Stack>
          </div>
        )}
        {!waiting && (
          <p className="note">
            You have judged every change in the set. <InternalLink to={practice.archive_url}>Open the archive →</InternalLink>
          </p>
        )}
        <p className="mono">
          {practice.reviewed_count} of {practice.item_count} judged
        </p>
      </Stack>
    </div>
  )
}

function CaseLine({entry}: {entry: CaseEntry}) {
  const navigate = useNavigate()
  const target = entry.latest?.url ?? entry.start_url
  return (
    <li className="case-line">
      <div>
        <p className="entry-title">{entry.title}</p>
        <p className="note">{entry.latest ? entry.latest.stage_label : entry.question}</p>
      </div>
      <Button size="small" trailingVisual={ArrowRightIcon} onClick={() => navigate(target)} aria-label={`${entry.latest ? 'Resume' : 'Start'}: ${entry.title}`}>
        {entry.latest ? 'Resume' : 'Start'}
      </Button>
    </li>
  )
}

function InvestigateEntry({data}: {data: HomeResponse}) {
  return (
    <div className="quiet entry-card">
      <Stack gap="condensed">
        <p className="eyebrow">Investigate · authored pending changes</p>
        <h2 className="display display-medium">Predict, run a bounded check, keep the evidence.</h2>
        <p className="note">Pending changes written for LiCode. A check speaks only for the path it runs.</p>
        <ul className="case-lines">
          {data.investigate.map((entry) => (
            <CaseLine key={entry.key} entry={entry} />
          ))}
        </ul>
        <p className="mono">
          {data.kept_count} {data.kept_count === 1 ? 'check' : 'checks'} kept ·{' '}
          <InternalLink to="/history">your history →</InternalLink>
        </p>
      </Stack>
    </div>
  )
}

function LastCarry({carry}: {carry: CarryRecord}) {
  return (
    <div className="quiet">
      <Stack gap="condensed">
        <p className="eyebrow">You carried this from practice</p>
        <h2 className="display display-small">“{carry.motif_name}”</h2>
        <p className="note">
          {carrySentence(carry)} Only the outcome was recorded, never what you found or where.
        </p>
      </Stack>
    </div>
  )
}

export function HomeScreen() {
  const {data, error, loading} = useApi<HomeResponse>('/api/home')
  useDocumentTitle(HOME_TITLE)
  if (loading) return <Loading label="Opening your work" />
  if (error || !data) return <Failure error={error ?? new Error('Home is unavailable.')} />
  const newcomer =
    data.practice.reviewed_count === 0 && data.investigation_count === 0 && data.track.progress.completed === 0
  let trackEmphasis: 'primary' | 'quiet' = 'primary'
  if (newcomer) trackEmphasis = 'quiet'
  let masthead = <Returning topics={data.topics} />
  if (newcomer) masthead = <Introduction data={data} />

  return (
    <PublicationLayout width="xlarge">
      <PageLayout.Content>
        <Stack gap="spacious">
          {masthead}
          <KeepWorkPrompt />
          <Continue data={data} />
          <TrackEntry summary={data.track} emphasis={trackEmphasis} others={data.other_tracks} />
          {!newcomer && (
            <div className="entry-grid">
              <PracticeEntry data={data} />
              <InvestigateEntry data={data} />
            </div>
          )}
          {data.last_carry && <LastCarry carry={data.last_carry} />}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
