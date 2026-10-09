import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {HistoryTabs} from '../components/HistoryTabs'
import type {ConfidenceLevel, InvestigationPatterns, MotifRow, PatternsResponse} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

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

function InvestigationSection({data}: {data: InvestigationPatterns}) {
  if (data.investigation_count === 0) {
    return (
      <div className="quiet">
        <Stack gap="condensed">
          <p className="eyebrow">Investigations · scoped execution evidence</p>
          <p className="note">
            No investigation steps yet. <InternalLink to="/investigate">Open an authored case →</InternalLink>
          </p>
        </Stack>
      </div>
    )
  }
  const certain = data.prediction_matched_first_settling_run + data.prediction_differed_from_first_settling_run
  return (
    <div className="quiet">
      <Stack gap="condensed">
        <p className="eyebrow">Investigations · scoped execution evidence</p>
        <table className="tbl">
          <tbody>
            <tr>
              <td>Investigations with at least one step</td>
              <td>{data.investigation_count}</td>
            </tr>
            <tr>
              <td>Predictions recorded before evidence</td>
              <td>
                {data.predictions}, of which {data.uncertain} said “can't tell yet”
              </td>
            </tr>
            <tr>
              <td>Predictions skipped</td>
              <td>{data.skipped}</td>
            </tr>
            <tr>
              <td>Investigations with a revision after evidence</td>
              <td>{data.revised}</td>
            </tr>
            <tr>
              <td>Calls made</td>
              <td>
                {data.calls}, {data.calls_needing_reaffirmation} needing reaffirmation on the current code and runtime
              </td>
            </tr>
            <tr>
              <td>Checks kept</td>
              <td>{data.kept}</td>
            </tr>
          </tbody>
        </table>
        <p className="note">
          {certain === 0
            ? 'No certain prediction has met a settling run on the same code yet.'
            : `Of your certain predictions, ${data.prediction_matched_first_settling_run} matched and ${data.prediction_differed_from_first_settling_run} differed from the first settling run on the same code.`}{' '}
          Each run exercises one path in an authored example. Earlier runs were observed on the LiCode server and newer runs
          in your browser. Both count here. These are counts of what happened, kept apart from practice, and none of them is a
          measure of your judgment or a problem found in your own code.
        </p>
      </Stack>
    </div>
  )
}

export function PatternsScreen() {
  const {data, error, loading} = useApi<PatternsResponse>('/api/patterns')
  useDocumentTitle(titled('Patterns'))
  if (loading) return <Loading label="Reading your history" />
  if (error || !data) return <Failure error={error ?? new Error('The patterns view is unavailable.')} />
  const practiced = data.history_count > 0

  return (
    <PublicationLayout>
      <PageLayout.Header>
        <Stack gap="condensed">
          <HistoryTabs active="patterns" />
          <h1 className="display display-hero">A mirror, not a grade.</h1>
          <p className="lede">
            Practice and investigation are read separately. Practice calls are set against recorded outcomes. Investigation
            results hold only for the path a check exercised. Nothing here is a rank, a target, or a comparison with anyone.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="normal">
          <InvestigationSection data={data.investigation} />

          {practiced ? (
            <>
              <p className="eyebrow">
                Practice · {data.history_count} {data.history_count === 1 ? 'call' : 'calls'} on historical changes ·{' '}
                {data.motifs.length} of {data.motif_count} motifs met on a change that carried a real problem
              </p>
              <Carried data={data} />

              <div className="grid2">
                <Precision precision={data.precision} />
                <Calibration confidence={data.confidence} />
              </div>

              <div className="quiet">
                <Stack gap="condensed">
                  <p className="eyebrow">Motifs you have met in practice</p>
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
                    A motif counts as met when you named the concern before the reveal. Four calls is not a pattern. It is
                    four calls.
                  </p>
                </Stack>
              </div>
            </>
          ) : (
            <div className="quiet">
              <Stack gap="condensed">
                <p className="eyebrow">Practice · recorded outcomes</p>
                <p className="note">
                  No practice calls yet. <InternalLink to="/archive">Open a historical change →</InternalLink>
                </p>
              </Stack>
            </div>
          )}
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
