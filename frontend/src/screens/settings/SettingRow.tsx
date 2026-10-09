import type {ReactNode} from 'react'

interface Props {
  label: string
  status?: ReactNode
  leading?: ReactNode
  children?: ReactNode
}

/** One setting: its label, at most one line of status, and its control. Anything longer opens from the control. */
export function SettingRow({label, status, leading, children}: Props) {
  return (
    <li className="setting-row">
      {leading && <div className="setting-row-leading">{leading}</div>}
      <div className="setting-row-text">
        <h3 className="setting-row-label">{label}</h3>
        {status && <p className="setting-row-status">{status}</p>}
      </div>
      {children && <div className="setting-row-control">{children}</div>}
    </li>
  )
}

/** A titled group of rows, which is how every settings section is built. */
export function SettingGroup({title, tone, children}: {title: string; tone?: 'danger'; children: ReactNode}) {
  return (
    <section className={tone === 'danger' ? 'setting-group setting-group--danger' : 'setting-group'} aria-label={title}>
      <h2 className="setting-group-title">{title}</h2>
      <ul className="setting-rows">{children}</ul>
    </section>
  )
}
