import {useEffect} from 'react'
import {Navigate, Route, Routes, useLocation, useParams} from 'react-router-dom'
import {Stack} from '@primer/react'
import {AppHeader, TEAM_SOON_STATE} from './components/AppHeader'
import {IdentityNotice} from './components/account/IdentityNotice'
import {ShortcutsDialog} from './components/ShortcutsDialog'
import {WayOut} from './components/AsyncState'
import {ArchiveScreen} from './screens/ArchiveScreen'
import {CarryScreen} from './screens/CarryScreen'
import {CaseScreen} from './screens/CaseScreen'
import {CheckScreen} from './screens/CheckScreen'
import {HistoryScreen} from './screens/HistoryScreen'
import {HomeScreen} from './screens/HomeScreen'
import {InvestigateScreen} from './screens/InvestigateScreen'
import {InvestigationScreen} from './screens/InvestigationScreen'
import {ItemScreen} from './screens/ItemScreen'
import {PatternsScreen} from './screens/PatternsScreen'
import {AccountSection} from './screens/settings/AccountSection'
import {ConnectionsSection} from './screens/settings/ConnectionsSection'
import {DataSection} from './screens/settings/DataSection'
import {SettingsLayout} from './screens/settings/SettingsLayout'
import {StackSection} from './screens/settings/StackSection'
import {TopicsSection} from './screens/settings/TopicsSection'
import {TrackScreen} from './screens/TrackScreen'
import {WelcomeScreen} from './screens/welcome/WelcomeScreen'
import {RuntimeLayout} from './runtime/RuntimeProvider'
import {titled, useDocumentTitle} from './pageTitle'

function NotFound() {
  useDocumentTitle(titled('Not found'))
  return (
    <Stack as="main" className="async-state register-publication" align="center" gap="condensed">
      <p className="eyebrow">404</p>
      <h1 className="display display-medium">Nothing lives at this address.</h1>
      <WayOut />
    </Stack>
  )
}

function ToItem() {
  const {slug = ''} = useParams()
  const location = useLocation()
  return <Navigate to={`/items/${slug}${location.search}`} replace />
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
        <Route path="/weekly" element={<Navigate to="/" replace />} />
        <Route path="/items/:slug" element={<ItemScreen />} />
        <Route path="/items/:slug/reveal" element={<ToItem />} />
        <Route path="/items/:slug/carry" element={<CarryScreen />} />
        <Route path="/tracks/:trackKey" element={<TrackScreen />} />
        <Route path="/cases/:caseKey" element={<CaseScreen />} />
        <Route element={<RuntimeLayout />}>
          <Route path="/investigate" element={<InvestigateScreen />} />
          <Route path="/investigate/:caseKey" element={<InvestigationScreen />} />
          <Route path="/checks/:checkId" element={<CheckScreen />} />
        </Route>
        <Route path="/history" element={<HistoryScreen />} />
        <Route path="/checks" element={<Navigate to="/history" replace />} />
        <Route path="/archive" element={<ArchiveScreen />} />
        <Route path="/patterns" element={<PatternsScreen />} />
        <Route path="/personal" element={<Navigate to="/patterns" replace />} />
        <Route path="/team" element={<Navigate to="/" replace state={TEAM_SOON_STATE} />} />
        <Route path="/welcome" element={<WelcomeScreen />} />
        <Route path="/welcome/:step" element={<WelcomeScreen />} />
        <Route path="/settings" element={<SettingsLayout />}>
          <Route index element={<AccountSection />} />
          <Route path="connections" element={<ConnectionsSection />} />
          <Route path="topics" element={<TopicsSection />} />
          <Route path="data" element={<DataSection />} />
          <Route path="stack" element={<StackSection />} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  )
}
