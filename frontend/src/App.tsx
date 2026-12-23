import {useEffect, useRef} from 'react'
import {Route, Routes, useLocation} from 'react-router-dom'
import {PageLayout} from '@primer/react'
import {AppHeader} from './components/AppHeader'
import {IdentityNotice} from './components/account/IdentityNotice'
import {ShortcutsDialog} from './components/ShortcutsDialog'
import {PublicationLayout} from './components/PageShell'
import {WayOut} from './components/AsyncState'
import {AboutScreen} from './screens/AboutScreen'
import {CaseScreen} from './screens/CaseScreen'
import {HistoryScreen} from './screens/HistoryScreen'
import {HomeScreen} from './screens/HomeScreen'
import {AccountSection} from './screens/settings/AccountSection'
import {DataSection} from './screens/settings/DataSection'
import {SettingsLayout} from './screens/settings/SettingsLayout'
import {TopicsSection} from './screens/settings/TopicsSection'
import {JourneyScreen} from './screens/JourneyScreen'
import {JourneysScreen} from './screens/JourneysScreen'
import {LanguageScreen} from './screens/LanguageScreen'
import {SitePageScreen} from './screens/SitePageScreen'
import {WelcomeScreen} from './screens/welcome/WelcomeScreen'
import {titled, useDocumentTitle} from './pageTitle'
import {focusMain, takeOver} from './publicDocument'
import {adoptRouteMetadata, clearRouteMetadata} from './routeMetadata'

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
    window.requestAnimationFrame(focusMain)
  }, [location.pathname])
  return null
}

/** The server's document describes the address it was asked for. Moving to another one replaces that description. */
function RouteMetadata() {
  const {pathname} = useLocation()
  const described = useRef(pathname)
  useEffect(() => {
    if (described.current === pathname) return
    described.current = pathname
    takeOver()
    clearRouteMetadata()
    const request = new AbortController()
    void adoptRouteMetadata(pathname, request.signal)
    return () => request.abort()
  }, [pathname])
  return null
}

export default function App() {
  return (
    <>
      <RouteEffects />
      <RouteMetadata />
      <AppHeader />
      <IdentityNotice />
      <ShortcutsDialog />
      <Routes>
        <Route path="/" element={<HomeScreen />} />
        <Route path="/about" element={<AboutScreen />} />
        <Route path="/contact" element={<SitePageScreen pageKey="contact" />} />
        <Route path="/privacy" element={<SitePageScreen pageKey="privacy" />} />
        <Route path="/how-to-practice-code-review" element={<SitePageScreen pageKey="how-to-practice-code-review" />} />
        <Route path="/terms" element={<SitePageScreen pageKey="terms" />} />
        <Route path="/python-code-review" element={<LanguageScreen key="python" pageKey="python-code-review" />} />
        <Route path="/go-code-review" element={<LanguageScreen key="go" pageKey="go-code-review" />} />
        <Route path="/journeys" element={<JourneysScreen />} />
        <Route path="/journeys/:journeyKey" element={<JourneyScreen />} />
        <Route path="/cases/:caseKey" element={<CaseScreen />} />
        <Route path="/history" element={<HistoryScreen />} />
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
