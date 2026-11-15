import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {HistoryTabs} from '../components/HistoryTabs'
import type {InvestigationPatterns, PatternsResponse} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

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
          in your browser. Both count here. These are counts of what happened, and none of them is a measure of your judgment or a
          problem found in your own code.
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

  return (
    <PublicationLayout>
      <PageLayout.Header>
        <Stack gap="condensed">
          <HistoryTabs active="patterns" />
          <h1 className="display display-hero">A mirror, not a grade.</h1>
          <p className="lede">
            Investigation results hold only for the path a check exercised. Nothing here is a rank, a target, or a comparison
            with anyone.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="normal">
          <InvestigationSection data={data.investigation} />
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
