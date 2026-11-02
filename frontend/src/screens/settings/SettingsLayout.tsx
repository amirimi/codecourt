import {PageLayout} from '@primer/react'
import {Outlet, useLocation} from 'react-router-dom'
import {PageTabs} from '../../components/PageTabs'
import {PublicationLayout} from '../../components/PageShell'
import {titled, useDocumentTitle} from '../../pageTitle'
import {SETTINGS_SECTIONS, sectionAt, sectionLabel} from './sections'

const TABS = SETTINGS_SECTIONS.map((section) => ({to: section.path, label: section.label}))

/** Settings as one narrow column: the headline, a row of tabs, then the chosen tab's groups. */
export function SettingsLayout() {
  const {pathname} = useLocation()
  const current = sectionAt(pathname)
  const path = SETTINGS_SECTIONS.find((section) => section.key === current)?.path ?? '/settings'
  useDocumentTitle(titled(`${sectionLabel(current)} · Settings`))

  return (
    <PublicationLayout width="large">
      <PageLayout.Content className="settings">
        <h1 className="display display-large settings-title">Settings</h1>
        <div className="settings-tabs">
          <PageTabs label="Settings sections" tabs={TABS} current={path} />
        </div>
        <div className="settings-content">
          <Outlet />
        </div>
      </PageLayout.Content>
    </PublicationLayout>
  )
}
