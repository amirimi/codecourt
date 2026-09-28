import {Button, PageLayout, Stack} from '@primer/react'
import {ArrowRightIcon} from '@primer/octicons-react'
import {useNavigate} from 'react-router-dom'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import type {CarryRecord, HomeResponse, PendingChangeReference, ReviewCard} from '../types'

function carrySentence(carry: CarryRecord) {
  if (carry.outcome === 'found') return 'You went looking in your own code and found one.'
  if (carry.outcome === 'looked_nothing') return 'You went looking in your own code and found nothing there.'
  return 'You set it aside for later.'
}

function LastCarry({carry}: {carry: CarryRecord}) {
  return (
    <div className="quiet">
      <Stack gap="condensed">
        <p className="eyebrow">You carried this</p>
        <h2 className="display display-medium">“{carry.motif_name}”</h2>
        <p className="note">
          {carrySentence(carry)} Only the outcome was recorded, never what you found or where.
        </p>
        <p className="mono">
          that is the whole point of this. → <InternalLink to="/patterns">see what else you carry</InternalLink>
        </p>
      </Stack>
    </div>
  )
}

function Waiting({card, remaining}: {card: ReviewCard; remaining: number}) {
  const navigate = useNavigate()
  return (
    <div className="quiet">
      <Stack gap="normal">
        <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
          <span className="tag">{card.tier}</span>
          <span className="mono">
            {card.repository} · {card.language}
            {card.version_context ? ` · ${card.version_context}` : ''}
          </span>
        </Stack>
        <Stack gap="condensed">
          <h2 className="display display-medium">{card.title}</h2>
          <p className="note measure">{card.purpose}</p>
        </Stack>
        <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
          <Button variant="primary" trailingVisual={ArrowRightIcon} onClick={() => navigate(card.url)}>
            Open the change
          </Button>
          <span className="mono">no account · one click to a call · outcome revealed after</span>
        </Stack>
        {remaining > 1 && (
          <p className="note">
            {remaining - 1} more waiting after this one. No queue to clear, no streak to keep.
          </p>
        )}
      </Stack>
    </div>
  )
}

function PendingChange({change}: {change: PendingChangeReference}) {
  const navigate = useNavigate()
  return (
    <div className="quiet">
      <Stack gap="normal">
        <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
          <span className="tag">{change.provenance_label}</span>
          <span className="mono">a pending change · Python · no outcome yet</span>
        </Stack>
        <Stack gap="condensed">
          <h2 className="display display-medium">{change.title}</h2>
          <p className="note measure">
            The change above already happened, so its outcome can be revealed. This one has no outcome. You predict what
            cancellation does, run a real check against the code, and keep the evidence.
          </p>
        </Stack>
        <Stack direction="horizontal" gap="condensed" align="center" wrap="wrap">
          <Button trailingVisual={ArrowRightIcon} onClick={() => navigate(change.url)}>
            Investigate
          </Button>
          {change.kept_count > 0 && (
            <span className="mono">
              <InternalLink to="/checks">
                {change.kept_count} kept {change.kept_count === 1 ? 'check' : 'checks'} →
              </InternalLink>
            </span>
          )}
        </Stack>
      </Stack>
    </div>
  )
}

export function HomeScreen() {
  const {data, error, loading} = useApi<HomeResponse>('/api/home')
  if (loading) return <Loading label="Opening today’s change" />
  if (error || !data) return <Failure error={error ?? new Error('Today’s change is unavailable.')} />

  return (
    <PublicationLayout width="xlarge">
      <PageLayout.Content>
        <div className="front">
          <Stack as="header" className="front-masthead" gap="normal">
            <Stack gap="condensed">
              <p className="eyebrow">REAL CHANGES. YOUR CALL BEFORE HINDSIGHT.</p>
              <h1 className="display display-hero">
                Someone shipped this.
                <br />
                Would you have?
              </h1>
            </Stack>
            <p className="lede">
              One change, two minutes. You make the call before you know the outcome, then you leave
              with something to go check in your own code.
            </p>
            <p className="note front-corpus">
              {data.item_count} changes in the corpus, {data.reviewed_count} judged in this browser,{' '}
              {data.response_count} calls recorded in all.{' '}
              <InternalLink to={data.archive_url}>Filter the archive</InternalLink> if you want a
              particular kind of change.
            </p>
          </Stack>

          <Stack gap="normal">
            {data.waiting ? (
              <Waiting card={data.waiting} remaining={data.remaining_count} />
            ) : (
              <div className="quiet">
                <Stack gap="condensed">
                  <h2 className="display display-medium">You have judged every change in the set.</h2>
                  <p className="note">
                    Nothing here repeats itself silently. Widen the set from the archive when you want
                    more.
                  </p>
                  <p className="mono">
                    <InternalLink to={data.archive_url}>open the archive →</InternalLink>
                  </p>
                </Stack>
              </div>
            )}

            <PendingChange change={data.pending_change} />

            {data.last_carry && <LastCarry carry={data.last_carry} />}
          </Stack>
        </div>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
