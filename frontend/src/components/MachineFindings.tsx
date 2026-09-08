import {Stack} from '@primer/react'
import type {Finding} from '../types'

interface Props {
  findings: Finding[]
  silence: string
  opened: Set<string>
  onOpen: (key: string) => void
}

export function MachineFindings({findings, silence, opened, onOpen}: Props) {
  return (
    <div className="railbox">
      <Stack gap="condensed">
        <h2 className="rail-heading">Reviewer findings · {findings.length}</h2>
        <div>
          {findings.map((finding) => {
            const expanded = opened.has(finding.key)
            return (
              <div className="finding" key={finding.key}>
                <button
                  type="button"
                  className="finding-label"
                  aria-expanded={expanded}
                  onClick={() => onOpen(finding.key)}
                >
                  {finding.label}
                </button>
                {expanded && <p className="finding-detail">{finding.detail}</p>}
              </div>
            )
          })}
          <p className="silence">{silence}</p>
        </div>
      </Stack>
    </div>
  )
}
