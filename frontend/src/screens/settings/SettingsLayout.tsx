import {useEffect} from 'react'
import {PageLayout} from '@primer/react'
import {Outlet, useLocation} from 'react-router-dom'
import {InternalLink} from '../../components/InternalLink'
import {PublicationLayout} from '../../components/PageShell'
import {titled, useDocumentTitle} from '../../pageTitle'
import {useMoreToTheRight} from '../../useMoreToTheRight'
import {SETTINGS_SECTIONS, sectionAt, sectionLabel} from './sections'

/** Settings as a list of sections beside the chosen one. On a phone the list becomes a row of tabs above it. */
export function SettingsLayout() {
  const {pathname} = useLocation()
  const current = sectionAt(pathname)
  const {row: nav, more} = useMoreToTheRight()
  let moreMarker: string | undefined
  if (more) moreMarker = ''
  useDocumentTitle(titled(`${sectionLabel(current)} · Settings`))

  useEffect(() => {
    nav.current?.querySelector('[aria-current="page"]')?.scrollIntoView({block: 'nearest', inline: 'nearest'})
  }, [current])

  return (
    <PublicationLayout width="large">
      <PageLayout.Content className="settings">
        <h1 className="settings-title">Settings</h1>
        <div className="settings-frame">
          <nav className="settings-nav" aria-label="Settings sections" ref={nav} data-more={moreMarker}>
            <ul>
              {SETTINGS_SECTIONS.map((section) => {
                let className = 'settings-nav-link'
                if (section.key === current) className = 'settings-nav-link on'
                return (
                  <li key={section.key}>
                    <InternalLink to={section.path} className={className} ariaCurrent={section.key === current}>
                      {section.label}
                    </InternalLink>
                  </li>
                )
              })}
            </ul>
          </nav>
          <div className="settings-content">
            <Outlet />
          </div>
        </div>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
