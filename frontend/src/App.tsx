import {useEffect} from 'react'
import {Navigate, Route, Routes, useLocation} from 'react-router-dom'
import {Stack} from '@primer/react'
import {AppHeader} from './components/AppHeader'
import {ArchiveScreen} from './screens/ArchiveScreen'
import {CarryScreen} from './screens/CarryScreen'
import {CheckScreen} from './screens/CheckScreen'
import {ChecksScreen} from './screens/ChecksScreen'
import {HomeScreen} from './screens/HomeScreen'
import {InvestigationScreen} from './screens/InvestigationScreen'
import {ItemScreen} from './screens/ItemScreen'
import {PatternsScreen} from './screens/PatternsScreen'
import {RevealScreen} from './screens/RevealScreen'
import {SettingsScreen} from './screens/SettingsScreen'
import {TeamScreen} from './screens/TeamScreen'

function NotFound() {
  return (
    <Stack as="main" className="async-state register-publication" align="center" gap="condensed">
      <p className="eyebrow">404</p>
      <h1 className="display display-medium">This page is not in the archive.</h1>
    </Stack>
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
  }, [location.pathname, location.search])
  return null
}

export default function App() {
  return (
    <>
      <RouteEffects />
      <AppHeader />
      <Routes>
        <Route path="/" element={<HomeScreen />} />
        <Route path="/weekly" element={<Navigate to="/" replace />} />
        <Route path="/items/:slug" element={<ItemScreen />} />
        <Route path="/items/:slug/why" element={<ItemScreen />} />
        <Route path="/items/:slug/reveal" element={<RevealScreen />} />
        <Route path="/items/:slug/carry" element={<CarryScreen />} />
        <Route path="/investigate/:caseKey" element={<InvestigationScreen />} />
        <Route path="/checks" element={<ChecksScreen />} />
        <Route path="/checks/:checkId" element={<CheckScreen />} />
        <Route path="/archive" element={<ArchiveScreen />} />
        <Route path="/patterns" element={<PatternsScreen />} />
        <Route path="/personal" element={<Navigate to="/patterns" replace />} />
        <Route path="/team" element={<TeamScreen />} />
        <Route path="/settings" element={<SettingsScreen />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  )
}
