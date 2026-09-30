import {Button, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {InvestigationRow, PracticeResumeRow} from '../components/ActivityRow'
import {Failure, Loading} from '../components/AsyncState'
import {DiffView} from '../components/DiffView'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {KeepWorkPrompt} from '../components/account/KeepWorkPrompt'
import {useIdentity} from '../identity/IdentityProvider'
import {listed} from '../text'
import type {CarryRecord, CaseEntry, CorpusFacts, HomeResponse, Specimen} from '../types'

const AUDIENCE = 'For engineers who approve code, including code an AI wrote'
const PROPOSITION = 'Make the call before you know how it ended.'

const OUTPUTS = [
  {
    title: 'Your call against the record',
    body: 'Merge, Request changes or Need more context, set beside what the repository actually did, at equal weight and with no score.',
  },
  {
    title: 'Your reasoning, read back',
    body: 'Write why before the reveal, then see which part of it the recorded outcome supported and what it missed.',
  },
  {
    title: 'A question for your own code',
    body: 'Each change carries a review motif, restated as a search you can run on your own repository.',
  },
  {
    title: 'Evidence you can keep',
    body: 'In Investigate you predict, run a bounded check in a real Python interpreter in your browser, and keep a record that reproduces on your machine.',
  },
]

function shortName(repository: string) {
  return repository.split('/').at(-1) ?? repository
}

function corpusSentence(corpus: CorpusFacts) {
  const sources = listed(corpus.repositories.map(shortName))
  return `${corpus.item_count} real changes from ${sources}. ${corpus.clean_count} of ${corpus.item_count} shipped clean.`
}

function SpecimenFigure({specimen}: {specimen: Specimen}) {
  return (
    <figure className="home-specimen" aria-labelledby="specimen-title">
      <figcaption>
        <p className="mono">
          next change · {specimen.repository} · {specimen.path}
        </p>
        <p className="entry-title" id="specimen-title">
          {specimen.title}
        </p>
      </figcaption>
      <div className="tool-band">
        <DiffView
          patch={specimen.patch}
          language={specimen.language}
          repository={specimen.repository}
          additions={specimen.additions}
          deletions={specimen.deletions}
          fileCount={1}
          compact
        />
      </div>
      <p className="note">
        The first {specimen.shown_lines} lines of the change. Its outcome is recorded and stays hidden until you make your
        call.
      </p>
    </figure>
  )
}

function Introduction({data}: {data: HomeResponse}) {
  const navigate = useNavigate()
  const {me} = useIdentity()
  const waiting = data.practice.waiting
  return (
    <section className="home-intro" aria-labelledby="home-title">
      <Stack as="header" gap="normal" className="home-masthead">
        <p className="eyebrow">{AUDIENCE}</p>
        <h1 className="display display-hero" id="home-title">
          {PROPOSITION}
        </h1>
        <p className="lede">
          Every change here is real, public and has a recorded outcome. You read the diff and its context, lock Merge,
          Request changes or Need more context, and only then see what the repository did and where your reasoning held.
        </p>
        <Stack direction="horizontal" gap="normal" align="center" wrap="wrap">
          {waiting && (
            <Button variant="primary" size="large" trailingVisual={ArrowRightIcon} onClick={() => navigate(waiting.url)}>
              Review a real change
            </Button>
          )}
          <InternalLink to="/investigate">Investigate a pending change →</InternalLink>
        </Stack>
        <p className="mono home-facts">{corpusSentence(data.corpus)}</p>
        {me.account === null && me.sign_in_available && (
          <p className="note">Your work stays in this browser. Sign in with Google to keep it on every device.</p>
        )}
      </Stack>
      {data.specimen && <SpecimenFigure specimen={data.specimen} />}
    </section>
  )
}

function Outputs() {
  return (
    <section className="home-outputs" aria-labelledby="outputs-heading">
      <h2 className="eyebrow" id="outputs-heading">
        What one round gives you
      </h2>
      <ul className="output-grid">
        {OUTPUTS.map((output) => (
          <li key={output.title}>
            <h3 className="display display-small">{output.title}</h3>
            <p className="note">{output.body}</p>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Returning() {
  return (
    <Stack as="header" gap="condensed" className="home-masthead">
      <p className="eyebrow">{AUDIENCE}</p>
      <h1 className="display display-large">Your work is where you left it.</h1>
      <p className="lede">
        {PROPOSITION} Practice sets your call beside a real change's recorded outcome. Investigate keeps the evidence from
        checks you run.
      </p>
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
        <p className="note">
          Real changes from public repositories, each with a recorded outcome. You decide before the outcome is shown, then
          take the reviewer's question to your own code.
        </p>
        {waiting ? (
          <div className="entry-next">
            <p className="mono">
              next · {waiting.repository} · {waiting.language}
            </p>
            <p className="entry-title">{waiting.title}</p>
            <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
              <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(waiting.url)}>
                Open the change
              </Button>
              <InternalLink to={practice.archive_url}>Browse all {practice.item_count}</InternalLink>
            </Stack>
          </div>
        ) : (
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
        <p className="note">
          Pending changes written for LiCode, with no recorded outcome. You run real checks against the code, and the result
          holds only for the path the check exercises.
        </p>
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
  if (loading) return <Loading label="Opening your work" />
  if (error || !data) return <Failure error={error ?? new Error('Home is unavailable.')} />
  const newcomer = data.practice.reviewed_count === 0 && data.investigation_count === 0

  return (
    <PublicationLayout width="xlarge">
      <PageLayout.Content>
        <Stack gap="spacious">
          {newcomer ? <Introduction data={data} /> : <Returning />}
          {newcomer && <Outputs />}
          <KeepWorkPrompt />
          <Continue data={data} />
          <div className="entry-grid">
            <PracticeEntry data={data} />
            <InvestigateEntry data={data} />
          </div>
          {data.last_carry && <LastCarry carry={data.last_carry} />}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
