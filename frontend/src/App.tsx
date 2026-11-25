import {useEffect} from 'react'
import {Route, Routes, useLocation} from 'react-router-dom'
import {PageLayout} from '@primer/react'
import {AppHeader} from './components/AppHeader'
import {IdentityNotice} from './components/account/IdentityNotice'
import {ShortcutsDialog} from './components/ShortcutsDialog'
import {PublicationLayout} from './components/PageShell'
import {WayOut} from './components/AsyncState'
import {AboutScreen} from './screens/AboutScreen'
import {CaseScreen} from './screens/CaseScreen'
import {CheckScreen} from './screens/CheckScreen'
import {HistoryScreen} from './screens/HistoryScreen'
import {HomeScreen} from './screens/HomeScreen'
import {InvestigationScreen} from './screens/InvestigationScreen'
import {PatternsScreen} from './screens/PatternsScreen'
import {AccountSection} from './screens/settings/AccountSection'
import {DataSection} from './screens/settings/DataSection'
import {SettingsLayout} from './screens/settings/SettingsLayout'
import {TopicsSection} from './screens/settings/TopicsSection'
import {JourneyScreen} from './screens/JourneyScreen'
import {JourneysScreen} from './screens/JourneysScreen'
import {SitePageScreen} from './screens/SitePageScreen'
import {WelcomeScreen} from './screens/welcome/WelcomeScreen'
import {RuntimeLayout} from './runtime/RuntimeProvider'
import {titled, useDocumentTitle} from './pageTitle'

function NotFound() {
  useDocumentTitle(titled('Not found'))
  return (
    <PublicationLayout>
      <PageLayout.Content>
        <div className="async-state">
          <p className="eyebrow">404</p>
          <h1 className="display display-medium">Nothing lives at this address.</h1>
          <WayOut />
        </div>
      </PageLayout.Content>
    </PublicationLayout>
  )
}

function RouteEffects() {
  const location = useLocation()
  useEffect(() => {
    window.scrollTo(0, 0)
    window.requestAnimationFrame(() => {
      const main = document.querySelector('main')
      if (!(main instanceof HTMLElement)) return
      main.tabIndex = -1
      main.focus({preventScroll: true})
      main.removeAttribute('tabindex')
    })
  }, [location.pathname])
  return null
}

export default function App() {
  return (
    <>
      <RouteEffects />
      <AppHeader />
      <IdentityNotice />
      <ShortcutsDialog />
      <Routes>
        <Route path="/" element={<HomeScreen />} />
        <Route path="/about" element={<AboutScreen />} />
        <Route path="/contact" element={<SitePageScreen pageKey="contact" />} />
        <Route path="/privacy" element={<SitePageScreen pageKey="privacy" />} />
        <Route path="/terms" element={<SitePageScreen pageKey="terms" />} />
        <Route path="/journeys" element={<JourneysScreen />} />
        <Route path="/journeys/:journeyKey" element={<JourneyScreen />} />
        <Route path="/cases/:caseKey" element={<CaseScreen />} />
        <Route element={<RuntimeLayout />}>
          <Route path="/investigate/:caseKey" element={<InvestigationScreen />} />
          <Route path="/checks/:checkId" element={<CheckScreen />} />
        </Route>
        <Route path="/history" element={<HistoryScreen />} />
        <Route path="/patterns" element={<PatternsScreen />} />
        <Route path="/welcome" element={<WelcomeScreen />} />
        <Route path="/welcome/:step" element={<WelcomeScreen />} />
        <Route path="/settings" element={<SettingsLayout />}>
          <Route index element={<AccountSection />} />
          <Route path="topics" element={<TopicsSection />} />
          <Route path="data" element={<DataSection />} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  )
}
