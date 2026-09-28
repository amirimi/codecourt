import {PageLayout, Stack} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import {PublicationLayout} from '../components/PageShell'
import {statusLabels} from '../investigation/describe'
import type {CheckSummary} from '../types'

const INVESTIGATION_URL = '/investigate/inference-request-cancellation'

export function ChecksScreen() {
  const {data, error, loading} = useApi<{checks: CheckSummary[]}>('/api/checks')
  if (loading) return <Loading label="Opening your kept checks" />
  if (error || !data) return <Failure error={error ?? new Error('Kept checks are unavailable.')} />

  return (
    <PublicationLayout>
      <PageLayout.Header>
        <Stack gap="condensed">
          <p className="eyebrow">Checks</p>
          <h1 className="display display-large">Evidence you kept.</h1>
          <p className="lede">
            Each one holds a claim, the code it ran against, the test, the command, the observation and its limits. Open
            one to reproduce or export it.
          </p>
        </Stack>
      </PageLayout.Header>
      <PageLayout.Content>
        {data.checks.length === 0 ? (
          <div className="quiet">
            <p className="note">
              Nothing kept in this browser yet. <InternalLink to={INVESTIGATION_URL}>Investigate the pending change →</InternalLink>
            </p>
          </div>
        ) : (
          <section className="tool-surface" aria-label="Kept checks">
            <ul className="corpus-list">
              {data.checks.map((check) => (
                <li key={check.id} className="corpus-row">
                  <p className="corpus-title">
                    <InternalLink to={check.url}>{check.check_label}</InternalLink>
                  </p>
                  <p className="note">
                    <b>{statusLabels[check.status]}</b> · {check.reason}
                  </p>
                  <p className="corpus-meta">
                    {check.provenance} · {check.title} · kept {new Date(check.kept_at).toLocaleString()}
                    {check.stale_reasons.length > 0 ? ' · earlier snapshot' : ' · current'}
                  </p>
                </li>
              ))}
            </ul>
          </section>
        )}
      </PageLayout.Content>
    </PublicationLayout>
  )
}
