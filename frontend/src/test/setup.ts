import '@testing-library/jest-dom/vitest'
import {notifyManager} from '@tanstack/react-query'

notifyManager.setScheduler(queueMicrotask)
