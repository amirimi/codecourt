import {StrictMode} from 'react'
import {createRoot} from 'react-dom/client'
import {BaseStyles, ThemeProvider} from '@primer/react'
import {BrowserRouter} from 'react-router-dom'
import '@primer/primitives/dist/css/functional/themes/light.css'
import 'react-diff-view/style/index.css'
import './styles/app.css'
import './styles/diff.css'
import App from './App'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider colorMode="day" dayScheme="light">
      <BaseStyles>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </BaseStyles>
    </ThemeProvider>
  </StrictMode>,
)
