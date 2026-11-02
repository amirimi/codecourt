import {InternalLink} from './InternalLink'

export interface PageTab {
  to: string
  label: string
}

/** Sibling views of one page as a row of monospace tabs, the current one underlined in the accent. */
export function PageTabs({label, tabs, current}: {label: string; tabs: readonly PageTab[]; current: string}) {
  return (
    <nav className="page-tabs" aria-label={label}>
      {tabs.map((tab) => {
        let className = 'page-tab'
        if (tab.to === current) className = 'page-tab on'
        return (
          <InternalLink key={tab.to} to={tab.to} className={className} ariaCurrent={tab.to === current}>
            {tab.label}
          </InternalLink>
        )
      })}
    </nav>
  )
}
