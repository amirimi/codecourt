import {useState} from 'react'
import {Button, PageHeader, PageLayout, Stack} from '@primer/react'
import {ArrowLeftIcon, DownloadIcon, KeyIcon, SyncIcon} from '@primer/octicons-react'
import {Detail} from '../components/Detail'
import {useNavigate, useParams} from 'react-router-dom'
import {currentOwner, requestJson, useApi} from '../api'
import {Failure, Loading} from '../components/AsyncState'
import {RuntimeStatus, runtimeReady} from '../components/investigation/RuntimeStatus'
import {ObservationTable} from '../components/investigation/ObservationTable'
import {SourceView} from '../components/investigation/SourceView'
import {statusLabels} from '../investigation/describe'
import {useRuntime} from '../runtime/RuntimeProvider'
import type {CheckDetail, Reproduction, RetainedRecord} from '../types'
import {titled, useDocumentTitle} from '../pageTitle'

function when(iso: string) {
  return new Date(iso).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'})
}

function PredictionSummary({record}: {record: RetainedRecord}) {
  const prediction = record.prediction
  if (prediction.skipped) {
    return <p className="note">Skipped. {prediction.meaning}</p>
  }
  return (
    <p className="note">
      <b>{prediction.label}</b>
      {prediction.confidence_label ? ` · ${prediction.confidence_label}` : ''}
      {prediction.note ? ` · “${prediction.note}”` : ''} · recorded {prediction.recorded}
      {prediction.snapshot ? ` on snapshot ${prediction.snapshot}` : ''}
    </p>
  )
}

function ReproductionLine({reproduction}: {reproduction: Reproduction}) {
  let outcome = 'The harness failed, so nothing was compared.'
  if (reproduction.reproduced === true) outcome = 'Reproduced the recorded observation.'
  if (reproduction.reproduced === false) outcome = 'The fresh observation differs from the record.'
  return (
    <li>
      <p className="note">
        <b>{when(reproduction.at)}</b> · {outcome} · {reproduction.place}
        {reproduction.detail ? ` · ${reproduction.detail}` : ''}
      </p>
      {reproduction.differences.length > 0 && (
        <ul className="trace">
          {reproduction.differences.map((difference) => (
            <li key={difference}>{difference}</li>
          ))}
        </ul>
      )}
    </li>
  )
}

export function CheckScreen() {
  const {checkId = ''} = useParams()
  const navigate = useNavigate()
  const {data, error, loading, setData} = useApi<{check: CheckDetail}>(`/api/checks/${checkId}`)
  useDocumentTitle(titled('Kept check'))
  const runtime = useRuntime()
  const [reproducing, setReproducing] = useState(false)
  const [status, setStatus] = useState('')

  async function reproduce(check: CheckDetail) {
    const owner = currentOwner()
    setReproducing(true)
    setStatus('Running the kept file in your browser…')
    try {
      const outcome = await runtime.run(check.record.reproduction.script, check.limits)
      if (currentOwner() !== owner) {
        setStatus('')
        return
      }
      if (outcome.status === 'stopped') {
        setStatus('Stopped. Nothing was recorded.')
        return
      }
      const execution = {script_sha256: check.record.reproduction.script_sha256, ...outcome.report}
      const response = await requestJson<{check: CheckDetail}>(`/api/checks/${checkId}/reproduce`, {
        method: 'POST',
        body: JSON.stringify({execution}),
      })
      setData(response)
      setStatus('')
    } catch (caught) {
      setStatus(caught instanceof Error ? caught.message : 'The reproduction could not run.')
    } finally {
      setReproducing(false)
    }
  }

  if (loading && !data) return <Loading label="Opening the kept check" />
  if (error || !data) return <Failure error={error ?? new Error('This check is unavailable.')} />
  const check = data.check
  const {record} = check
  const stale = check.stale_reasons.length > 0

  return (
    <PageLayout containerWidth="xlarge" padding="none" rowGap="normal" columnGap="normal" className="register-tool kept-check">
      <PageLayout.Header divider="line">
        <PageHeader>
          <PageHeader.TitleArea variant="large">
            <PageHeader.Title as="h1">{record.claim.question}</PageHeader.Title>
          </PageHeader.TitleArea>
          <PageHeader.Actions>
            <Button size="small" leadingVisual={ArrowLeftIcon} onClick={() => navigate(check.investigation_url)}>
              Back to run {record.observation.run}
            </Button>
          </PageHeader.Actions>
          <PageHeader.Description>
            <Stack gap="none">
              <span className="mono">
                <span className="tag">Kept check</span> {record.case.provenance} · {record.case.title} · kept{' '}
                {when(record.kept_at)} from run {record.observation.run}
              </span>
              <span className="note">
                {stale
                  ? `Earlier evidence. ${check.stale_reasons.join(' ')} It describes snapshot ${record.snapshot.identity.slice(0, 7)} only, and the investigation is now at ${check.current_snapshot_short}.`
                  : `Current. The code under review, the harness and the runtime match this record.`}
              </span>
            </Stack>
          </PageHeader.Description>
        </PageHeader>
      </PageLayout.Header>

      <PageLayout.Content width="full">
        <Stack gap="normal">
          <section className="observation" aria-labelledby="kept-claim">
            <div className="claim-line">
              <span className="claim-status">{statusLabels[record.interpretation.status]}</span>
              <p>
                <span className="claim-text" id="kept-claim">
                  {record.claim.text}
                </span>
                <span className="claim-reason">{record.interpretation.reason}</span>
              </p>
            </div>
            <p className="mono scope-line">Scope · {record.interpretation.scope}</p>
            <p className="mono">
              {check.execution.label} · {when(record.observation.executed_at)}
            </p>
            {check.execution.note && <p className="note">{check.execution.note}</p>}
            <ObservationTable
              rows={check.table}
              snapshot={`${record.snapshot.edited ? 'edited' : 'proposed'} ${record.snapshot.identity.slice(0, 7)}`}
              comparisonShort={check.comparison_short}
              sentence={`The comparison is ${record.comparison.label.charAt(0).toLowerCase()}${record.comparison.label.slice(1)}`}
            />
          </section>

          <section className="code-pane" aria-label="Code under review at the time">
            <div className="code-subhead">
              <p className="mono">
                {record.snapshot.reviewed_path} · {record.snapshot.function} · snapshot {record.snapshot.identity.slice(0, 7)}
                {record.snapshot.edited ? ' · edited during review' : ''}
              </p>
            </div>
            <SourceView source={record.snapshot.source} language="python" label="Code under review" />
          </section>

          <section className="code-pane" aria-label="Regression test">
            <div className="code-subhead">
              <p className="mono">
                {record.test.label} · asserts {record.requirement.id} · harness {record.test.harness_sha256.slice(0, 7)}
              </p>
            </div>
            <SourceView source={record.test.regression_test} language="python" label="Regression test" />
          </section>
        </Stack>
      </PageLayout.Content>

      <PageLayout.Pane position="end" width="large" divider="line" aria-label="Record">
        <Stack gap="normal">
          <div className="railbox">
            <Stack gap="condensed">
              <h2 className="rail-heading">Reproduce</h2>
              <pre className="cmd">{record.reproduction.command}</pre>
              <p className="note">
                {enforcer(check)} enforced {check.execution.limits.join(', ')} on the recorded run. Running the exported
                file directly does not.
              </p>
              <RuntimeStatus state={runtime.state} onRetry={runtime.retry} />
              <Stack direction="horizontal" gap="condensed" wrap="wrap">
                <Button
                  size="small"
                  leadingVisual={SyncIcon}
                  loading={reproducing}
                  disabled={!reproducing && !runtimeReady(runtime.state)}
                  onClick={() => void reproduce(check)}
                >
                  Reproduce now
                </Button>
                <Button size="small" leadingVisual={DownloadIcon} as="a" href={check.downloads.script} download={record.reproduction.file}>
                  Check file
                </Button>
                <Button size="small" leadingVisual={DownloadIcon} as="a" href={check.downloads.record} download>
                  Evidence record
                </Button>
              </Stack>
              <p className="form-status" role="status">
                {status}
              </p>
              {check.reproductions.length > 0 && (
                <ol className="reproductions">
                  {check.reproductions.map((reproduction) => (
                    <ReproductionLine key={reproduction.seq} reproduction={reproduction} />
                  ))}
                </ol>
              )}
            </Stack>
          </div>

          <div className="railbox">
            <Stack gap="condensed">
              <h2 className="rail-heading">Before the evidence</h2>
              <PredictionSummary record={record} />
              {record.revisions.map((revision, index) => (
                <p className="note" key={revision.at}>
                  Revision {index + 1} after run {revision.after_run}: <b>{revision.label}</b>
                  {revision.confidence_label ? ` · ${revision.confidence_label}` : ''}
                </p>
              ))}
            </Stack>
          </div>

          <div className="railbox">
            <Stack gap="condensed">
              <h2 className="rail-heading">Intended and decided</h2>
              <p className="note">
                <b>{record.requirement.id}</b> {record.requirement.text} {record.requirement.basis}
              </p>
              <CallAtKeep check={check} />
            </Stack>
          </div>

          <div className="railbox">
            <Stack gap="condensed">
              <h2 className="rail-heading">What this does not establish</h2>
              <ul className="limits">
                {record.limitations.map((limitation) => (
                  <li key={limitation}>{limitation}</li>
                ))}
              </ul>
            </Stack>
          </div>

          <Detail icon={KeyIcon} label="Identities">
            <dl className="facts">
              <dt>Snapshot</dt>
              <dd className="mono">{record.snapshot.identity}</dd>
              {Object.entries(record.snapshot.files).map(([path, digest]) => (
                <FactRow key={path} label={path} value={digest} />
              ))}
              <dt>Comparison</dt>
              <dd className="mono">{record.comparison.identity}</dd>
              <dt>Harness</dt>
              <dd className="mono">{record.test.harness_sha256}</dd>
              <dt>Check file</dt>
              <dd className="mono">{record.reproduction.script_sha256}</dd>
              <dt>Observed</dt>
              <dd>{check.execution.label}</dd>
            </dl>
          </Detail>


        </Stack>
      </PageLayout.Pane>
    </PageLayout>
  )
}

function enforcer(check: CheckDetail) {
  if (check.execution.where === 'browser') return 'Your browser'
  return 'The LiCode server'
}

function bindingSentence(check: CheckDetail) {
  const {record, call_binding: binding} = check
  const call = record.decision
  if (!call) return 'No call covered this code when it was kept.'
  const note = call.note ? ` · “${call.note}”` : ''
  switch (binding.status) {
    case 'none':
    case 'covers':
      return `Your call on this code when it was kept: ${call.label}${note}.`
    case 'other_code':
      return `This record, kept before calls were bound to code, names ${call.label}. That call was made on ${binding.snapshot}, not on the code kept here, so it does not approve it.`
    case 'other_context':
      return `This record names ${call.label}, made on this code but under a different run context. ${binding.reasons.join(' ')}`
    case 'same_code_unknown_context':
      return `This record, kept before calls were bound to code, names ${call.label}. The log shows it was made on this code, ${binding.snapshot}. ${binding.reasons.join(' ')} So it cannot be read as covering the harness and runtime this check ran on.`
    case 'unknown':
      return `This record, kept before calls were bound to code, names ${call.label}. ${binding.reasons.join(' ')}`
  }
}

function CallAtKeep({check}: {check: CheckDetail}) {
  const others = check.record.calls_on_other_code ?? []
  return (
    <>
      <p className="note">{bindingSentence(check)}</p>
      {others.length > 0 && (
        <p className="note">
          Calls on other code, kept as history:{' '}
          {others.map((other) => `${other.label} on ${other.snapshot}`).join(', ')}.
        </p>
      )}
    </>
  )
}

function FactRow({label, value}: {label: string; value: string}) {
  return (
    <>
      <dt className="mono">{label}</dt>
      <dd className="mono">{value}</dd>
    </>
  )
}
