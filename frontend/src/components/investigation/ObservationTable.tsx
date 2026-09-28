import {requestPhrase, workerPhrase} from '../../investigation/describe'
import type {VersionObservation} from '../../types'

interface Props {
  versions: {proposed: VersionObservation; comparison: VersionObservation}
  snapshotShort: string
  edited: boolean
  sentence: string
}

function workerCell(version: VersionObservation, field: 'worker_at_request_end' | 'worker') {
  if (version.status !== 'observed') return '—'
  return workerPhrase(version[field])
}

export function ObservationTable({versions, snapshotShort, edited, sentence}: Props) {
  const {proposed, comparison} = versions
  return (
    <div className="observation-table-wrap">
      <table className="observation-table">
        <thead>
          <tr>
            <th scope="col">
              <span className="visually-hidden">Observed</span>
            </th>
            <th scope="col">
              Proposed
              <span className="mono">
                snapshot {snapshotShort}
                {edited ? ' · your edit' : ''}
              </span>
            </th>
            <th scope="col">
              Comparison
              <span className="mono">await task</span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Request</th>
            <td>{requestPhrase(proposed)}</td>
            <td>{requestPhrase(comparison)}</td>
          </tr>
          <tr>
            <th scope="row">Worker when the request finished</th>
            <td>{workerCell(proposed, 'worker_at_request_end')}</td>
            <td>{workerCell(comparison, 'worker_at_request_end')}</td>
          </tr>
          <tr>
            <th scope="row">Worker at inspection, before cleanup</th>
            <td>{workerCell(proposed, 'worker')}</td>
            <td>{workerCell(comparison, 'worker')}</td>
          </tr>
        </tbody>
      </table>
      <p className="note">{sentence}</p>
    </div>
  )
}
