import type {TableRow} from '../../types'

interface Props {
  rows: TableRow[]
  snapshot: string
  comparisonShort: string
  sentence: string
}

export function ObservationTable({rows, snapshot, comparisonShort, sentence}: Props) {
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
              <span className="mono">{snapshot}</span>
            </th>
            <th scope="col">
              Comparison
              <span className="mono">{comparisonShort}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label}>
              <th scope="row">{row.label}</th>
              <td>{row.proposed}</td>
              <td>{row.comparison}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">{sentence}</p>
    </div>
  )
}
