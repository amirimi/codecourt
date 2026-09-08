import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import type {ConfidenceLevel, MotifRow, PatternsResponse} from '../types'

function motifNote(row: MotifRow) {
  if (!row.enough) return '1 seen · too few to read'
  return `${row.surfaced} of ${row.observations} surfaced`
}

function Carried({data}: {data: PatternsResponse}) {
  return (
    <div className="quiet">
      <Stack gap="condensed">
        <p className="eyebrow">What you carried, and what it found</p>
        {data.carried.length === 0 ? (
          <p className="note">
            Nothing carried yet. The carry screen follows the reveal, and it is the only thing here that
            reaches your own repositories.
          </p>
        ) : (
          <table className="tbl">
            <tbody>
              {data.carried.map((row) => (
                <tr key={row.motif_key}>
                  <td>{row.name}</td>
                  <td>{row.outcome_label.toLowerCase()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="note">
          {data.found_count === 0
            ? 'No hits recorded in your own code yet. Only the outcome is stored, never what you found or where.'
            : `${data.found_count} real ${data.found_count === 1 ? 'problem in your own code' : 'problems in your own repositories'}, found because you saw the shape in someone else's first. This is the only number here that means anything outside this site.`}
        </p>
      </Stack>
    </div>
  )
}

function Precision({precision}: {precision: PatternsResponse['precision']}) {
  return (
    <div className="metric">
      <Stack gap="none">
        <p className="eyebrow">Clean-diff precision</p>
        {precision === null && (
          <>
            <span className="stat-figure">no data</span>
            <p className="note">
              No clean-diff observations yet. This asks how often you request changes on code that
              shipped without a known problem.
            </p>
          </>
        )}
        {precision !== null && !precision.enough && (
          <>
            <span className="stat-figure">
              {precision.blocked}/{precision.clean_count}
            </span>
            <p className="note">
              clean diffs blocked, out of {precision.clean_count} judged. Too few to read as a rate.
              Percentages appear at five.
            </p>
          </>
        )}
        {precision !== null && precision.enough && (
          <>
            <span className="stat-figure">{precision.personal}%</span>
            <p className="note">
              of the changes that shipped clean and stayed clean, you blocked. The median here is{' '}
              {precision.median}%. Nobody at work will ever tell you this number.
            </p>
          </>
        )}
      </Stack>
    </div>
  )
}

function highestLevelUsed(levels: ConfidenceLevel[]): ConfidenceLevel | undefined {
  return [...levels].reverse().find((level) => level.calls > 0)
}

function Calibration({confidence}: {confidence: PatternsResponse['confidence']}) {
  const top = highestLevelUsed(confidence.levels)
  return (
    <div className="metric">
      <Stack gap="none">
        <p className="eyebrow">When you were certain</p>
        {!confidence.enough || !top ? (
          <>
            <span className="stat-figure">{confidence.call_count}</span>
            <p className="note">
              calls carry a confidence rating so far. Below five there is nothing here worth reading as
              a rate, so this stays a count.
            </p>
          </>
        ) : (
          <>
            <span className="stat-figure">
              {top.matched}/{top.calls}
            </span>
            <p className="note">
              of the {top.calls === 1 ? 'one call' : `${top.calls} calls`} you rated “
              {top.label.toLowerCase()}” matched the later record, out of {confidence.call_count} rated
              calls in all. A footnote, not a headline.
            </p>
          </>
        )}
      </Stack>
    </div>
  )
}

export function PatternsScreen() {
  const {data, error, loading} = useApi<PatternsResponse>('/api/patterns')
  if (loading) return <Loading label="Reading this browser’s history" />
  if (error || !data) return <Failure error={error ?? new Error('The patterns view is unavailable.')} />

  if (data.history_count === 0) {
    return (
      <PublicationLayout>
        <PageLayout.Header>
          <Stack gap="condensed">
            <p className="eyebrow">Your review patterns</p>
            <h1 className="display display-hero">A mirror, not a grade.</h1>
          </Stack>
        </PageLayout.Header>
        <PageLayout.Content>
          <Stack gap="condensed">
            <h2 className="display display-large">No calls in this browser yet.</h2>
            <p className="lede">
              The first observation appears after you make a call. Nothing here is a rank or a target.
            </p>
            <p className="mono">
              <InternalLink to="/">open today’s change →</InternalLink>
            </p>
          </Stack>
        </PageLayout.Content>
      </PublicationLayout>
    )
  }

  return (
    <PublicationLayout>
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">Your review patterns</p>
          <h1 className="display display-hero">A mirror, not a grade.</h1>
          <p className="lede">
            {data.history_count} {data.history_count === 1 ? 'call' : 'calls'}, {data.motifs.length} of{' '}
            {data.motif_count} motifs encountered on a change that carried a real problem. Nothing here
            is a rank or a target, and nothing is compared to another person.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="normal">
          <Carried data={data} />

          <div className="grid2">
            <Precision precision={data.precision} />
            <Calibration confidence={data.confidence} />
          </div>

          <div className="quiet">
            <Stack gap="condensed">
              <p className="eyebrow">Motifs you have met</p>
              <table className="tbl">
                <tbody>
                  {data.motifs.map((row) => (
                    <tr key={row.motif_key}>
                      <td>{row.name}</td>
                      <td>{motifNote(row)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="note">
                A motif counts as met when you named the concern before the reveal. Four calls is not a
                pattern; it is four calls.
              </p>
            </Stack>
          </div>
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
