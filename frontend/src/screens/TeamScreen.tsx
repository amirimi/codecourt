import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {PublicationLayout} from '../components/PageShell'
import type {TeamMotifRow, TeamResponse} from '../types'

function motifNote(row: TeamMotifRow) {
  const missed = row.observations - row.surfaced
  if (missed > row.surfaced) return `missed ${missed} of ${row.observations} · n=${row.observations}`
  return `surfaced ${row.surfaced} of ${row.observations} · n=${row.observations}`
}

function thinnestMotif(rows: TeamMotifRow[]) {
  const row = rows.at(0)
  if (!row || row.engineers_missing < 2) return null
  return `${row.engineers_missing} of ${row.engineer_count} engineers have missed “${row.name}” at least once. That is a team property rather than ${row.engineers_missing} individual ones, and it is fixable in a single afternoon of shared reading.`
}

export function TeamScreen() {
  const {data, error, loading} = useApi<TeamResponse>('/api/team')
  if (loading) return <Loading label="Reading the team’s calls" />
  if (error || !data) return <Failure error={error ?? new Error('The team view is unavailable.')} />
  const {coverage, clean_precision: precision} = data
  const thin = thinnestMotif(data.motifs)

  return (
    <PublicationLayout>
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">Team view</p>
          <h1 className="display display-hero">Where this team's judgment is thin.</h1>
          <p className="lede">
            {data.name} · {data.engineer_count} engineers · {data.call_count} calls
            {data.since ? ` since ${data.since}` : ''}. No individual is named, ranked, or comparable
            here. Engineers see their own page only.
          </p>
          <dl className="scope-list">
            <dt>Who</dt>
            <dd>{data.scope.population}</dd>
            <dt>What</dt>
            <dd>{data.scope.activity}</dd>
            <dt>Not included</dt>
            <dd>{data.scope.excluded}</dd>
          </dl>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        <Stack gap="normal">
          <div className="quiet">
            <Stack gap="condensed">
              <p className="eyebrow">Coverage on the same changes</p>
              <table className="tbl">
                <tbody>
                  <tr>
                    <td>Caught by the tool and by humans</td>
                    <td>{coverage.both}</td>
                  </tr>
                  <tr>
                    <td>Caught by the tool, missed by humans</td>
                    <td>{coverage.tool_only}</td>
                  </tr>
                  <tr>
                    <td>Caught by humans, missed by the tool</td>
                    <td>{coverage.humans_only}</td>
                  </tr>
                  <tr>
                    <td>Missed by both</td>
                    <td>{coverage.neither}</td>
                  </tr>
                </tbody>
              </table>
              <p className="note">
                {coverage.problem_calls} calls on changes that carried a real problem. The last row is
                the only one that reaches production. It is also the only one no vendor benchmark
                reports, because measuring it requires knowing what actually happened afterwards.
              </p>
            </Stack>
          </div>

          <div className="quiet">
            <Stack gap="condensed">
              <p className="eyebrow">Motifs this team does not surface</p>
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
              {thin && <p className="note">{thin}</p>}
            </Stack>
          </div>

          <div className="quiet">
            <Stack gap="condensed">
              <p className="eyebrow">Blocked changes that were fine</p>
              {precision.rate === null ? (
                <p className="lede">
                  This team has blocked {precision.blocked} of {precision.clean_calls} changes that
                  shipped clean and stayed clean. Percentages appear at five.
                </p>
              ) : (
                <p className="lede">
                  This team requests changes on <span className="mono">{precision.rate}%</span> of diffs
                  that shipped clean and stayed clean.
                </p>
              )}
              <p className="note">
                Review cost is usually counted in defects missed. This is the other half of the bill, and
                it is paid in other people's afternoons.
              </p>
            </Stack>
          </div>
        </Stack>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
