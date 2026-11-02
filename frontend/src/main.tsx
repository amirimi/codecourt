import {StrictMode} from 'react'
import {createRoot} from 'react-dom/client'
import {BaseStyles} from '@primer/react'
import {QueryClientProvider} from '@tanstack/react-query'
import {BrowserRouter} from 'react-router-dom'
import '@primer/primitives/dist/css/functional/themes/light.css'
import '@primer/primitives/dist/css/functional/themes/dark.css'
import 'react-diff-view/style/index.css'
import './styles/app.css'
import './styles/diff.css'
import App from './App'
import {AppTheme} from './AppTheme'
import {installAnalytics} from './analytics'
import {CrashBoundary} from './components/CrashBoundary'
import {startMonitoring} from './monitoring'
import {IdentityProvider} from './identity/IdentityProvider'
import {createQueryClient} from './queryClient'

const queryClient = createQueryClient()
installAnalytics()
startMonitoring()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AppTheme>
      <BaseStyles>
        <QueryClientProvider client={queryClient}>
          <BrowserRouter>
            <CrashBoundary>
              <IdentityProvider>
                <App />
              </IdentityProvider>
            </CrashBoundary>
          </BrowserRouter>
        </QueryClientProvider>
      </BaseStyles>
    </AppTheme>
  </StrictMode>,
)
