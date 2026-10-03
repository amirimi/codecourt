import '@testing-library/jest-dom/vitest'
import {cleanup} from '@testing-library/react'
import {notifyManager} from '@tanstack/react-query'
import {afterEach} from 'vitest'

notifyManager.setScheduler(queueMicrotask)
afterEach(cleanup)
