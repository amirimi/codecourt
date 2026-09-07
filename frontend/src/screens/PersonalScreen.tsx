import {CounterLabel, Label, PageLayout, Stack, Text} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import type {PatternRow, PersonalResponse} from '../types'

function PatternMap({title, subtitle, rows}: {title: string; subtitle: string; rows: PatternRow[]}) {
  return (
    <Stack as="section" gap="normal">
      <Stack direction="horizontal" justify="space-between" align="start" gap="condensed">
        <Stack gap="none">
          <p className="eyebrow">{subtitle}</p>
          <h2 className="display display-large">{title}</h2>
        </Stack>
        <CounterLabel>{rows.reduce((sum, row) => sum + row.observations, 0)}</CounterLabel>
      </Stack>
      <Stack gap="none">
        {rows.map((row) => (
          <article className="index-row" key={row.label}>
            <Stack direction="horizontal" justify="space-between" align="end" gap="normal">
              <Stack gap="condensed">
                <Label variant="secondary">{row.signal}</Label>
                <h3 className="display display-small">{row.label}</h3>
              </Stack>
              <Stack gap="none" align="end">
                <span className="stat-figure">{row.surfaced}</span>
                <Text size="small" className="body-muted">surfaced / {row.observations}</Text>
              </Stack>
            </Stack>
          </article>
        ))}
      </Stack>
    </Stack>
  )
}

export function PersonalScreen() {
  const {data, error, loading} = useApi<PersonalResponse>('/api/personal')
  if (loading) return <Loading label="Reading this browser’s history" />
  if (error || !data) return <Failure error={error ?? new Error('The personal view is unavailable.')} />

  return (
    <PageLayout containerWidth="xlarge" padding="none" rowGap="normal" className="register-publication register-voice">
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">YOUR REVIEW PATTERNS</p>
          <h1 className="display display-hero">A mirror, not a grade.</h1>
          <p className="lede measure">
            Computed from the judgments saved in this browser. Nothing here is a rank or a target.
          </p>
        </Stack>
      </PageLayout.Header>

      <PageLayout.Content>
        {data.history_count === 0 ? (
          <Stack gap="condensed">
            <p className="display display-hero" aria-hidden="true">00</p>
            <h2 className="display display-large">No judgments in this browser yet.</h2>
            <p className="lede measure">
              The first observation appears after you make a call. Clean-diff precision needs at least two
              clean changes.
            </p>
            <InternalLink to="/archive">Choose an item →</InternalLink>
          </Stack>
        ) : (
          <Stack gap="spacious">
            <div className="figure-pair">
              <PatternMap
                title="Motif map"
                subtitle={`${data.history_count} OBSERVATION${data.history_count === 1 ? '' : 'S'}`}
                rows={data.motif_map}
              />
              <PatternMap title="Topic breakdown" subtitle="DOMAIN VIEW" rows={data.topic_map} />
            </div>
            <hr className="rule" />
            <Stack as="section" gap="normal">
              <p className="eyebrow">CLEAN-DIFF PRECISION</p>
              {data.precision ? (
                <Stack gap="condensed">
                  <p className="display display-large measure">
                    You request changes on {data.precision.personal}% of diffs that shipped clean. The median
                    here is {data.precision.median}%.
                  </p>
                  <Text className="body-muted">
                    Your number uses {data.precision.clean_count} clean diffs from this browser. The median uses
                    every browser session with a clean-diff judgment.
                  </Text>
                </Stack>
              ) : data.clean_count === 1 ? (
                <Stack gap="condensed">
                  <h2 className="display display-large">One clean diff is too early to summarize.</h2>
                  <Text className="body-muted">
                    That judgment is stored. This view will show both rates after one more clean item.
                  </Text>
                </Stack>
              ) : (
                <Stack gap="condensed">
                  <h2 className="display display-large">No clean-diff observations yet.</h2>
                  <Text className="body-muted">
                    This asks how often you request changes on code that shipped without a known problem.
                  </Text>
                </Stack>
              )}
            </Stack>
          </Stack>
        )}
      </PageLayout.Content>
    </PageLayout>
  )
}
