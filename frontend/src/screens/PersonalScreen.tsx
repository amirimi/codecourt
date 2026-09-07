import {CounterLabel, Label} from '@primer/react'
import {useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {InternalLink} from '../components/InternalLink'
import type {PatternRow, PersonalResponse} from '../types'

function PatternMap({title, subtitle, rows}: {title: string; subtitle: string; rows: PatternRow[]}) {
  return (
    <section className="pattern-panel">
      <header>
        <div><p className="eyebrow">{subtitle}</p><h2>{title}</h2></div>
        <CounterLabel>{rows.reduce((sum, row) => sum + row.observations, 0)}</CounterLabel>
      </header>
      <div className="pattern-list">
        {rows.map((row) => (
          <article key={row.label}>
            <div><Label variant="secondary">{row.signal}</Label><h3>{row.label}</h3></div>
            <p><strong>{row.surfaced}</strong><span> surfaced / {row.observations}</span></p>
          </article>
        ))}
      </div>
    </section>
  )
}

export function PersonalScreen() {
  const {data, error, loading} = useApi<PersonalResponse>('/api/personal')
  if (loading) return <Loading label="Reading this browser’s history" />
  if (error || !data) return <Failure error={error ?? new Error('The personal view is unavailable.')} />

  return (
    <main className="publication-page personal-page">
      <header className="publication-heading">
        <div><p className="eyebrow">YOUR REVIEW PATTERNS</p><h1>A mirror, not a grade.</h1></div>
        <p>Computed from the judgments saved in this browser. Nothing here is a rank or a target.</p>
      </header>

      {data.history_count === 0 ? (
        <section className="plain-empty-state personal-empty">
          <p className="empty-index">00</p>
          <h2>No judgments in this browser yet.</h2>
          <p>The first observation appears after you make a call. Clean-diff precision needs at least two clean changes.</p>
          <InternalLink to="/archive">Choose an item →</InternalLink>
        </section>
      ) : (
        <div className="personal-grid">
          <PatternMap title="Motif map" subtitle={`${data.history_count} OBSERVATION${data.history_count === 1 ? '' : 'S'}`} rows={data.motif_map} />
          <PatternMap title="Topic breakdown" subtitle="DOMAIN VIEW" rows={data.topic_map} />
          <section className="precision-panel">
            <p className="eyebrow">CLEAN-DIFF PRECISION</p>
            {data.precision ? (
              <>
                <p className="precision-statement">You request changes on <strong>{data.precision.personal}%</strong> of diffs that shipped clean. The median here is <strong>{data.precision.median}%</strong>.</p>
                <p>Your number uses {data.precision.clean_count} clean diffs from this browser. The median uses every browser session with a clean-diff judgment.</p>
              </>
            ) : data.clean_count === 1 ? (
              <><h2>One clean diff is too early to summarize.</h2><p>That judgment is stored. This view will show both rates after one more clean item.</p></>
            ) : (
              <><h2>No clean-diff observations yet.</h2><p>This asks how often you request changes on code that shipped without a known problem.</p></>
            )}
          </section>
        </div>
      )}
    </main>
  )
}
