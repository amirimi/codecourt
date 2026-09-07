import {useEffect} from 'react'
import {Navigate, Route, Routes, useLocation} from 'react-router-dom'
import {Stack} from '@primer/react'
import {AppHeader} from './components/AppHeader'
import {ArchiveScreen} from './screens/ArchiveScreen'
import {HomeScreen} from './screens/HomeScreen'
import {ItemScreen} from './screens/ItemScreen'
import {PersonalScreen} from './screens/PersonalScreen'
import {ReflectionScreen} from './screens/ReflectionScreen'
import {RevealScreen} from './screens/RevealScreen'
import {SettingsScreen} from './screens/SettingsScreen'

function NotFound() {
  return (
    <Stack as="main" className="async-state" align="center" gap="condensed">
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
        <Route path="/items/:slug/why" element={<ReflectionScreen />} />
        <Route path="/items/:slug/reveal" element={<RevealScreen />} />
        <Route path="/archive" element={<ArchiveScreen />} />
        <Route path="/personal" element={<PersonalScreen />} />
        <Route path="/settings" element={<SettingsScreen />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </>
  )
}
