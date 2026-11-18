import {afterEach, describe, expect, it} from 'vitest'
import {
  clearPreparedCall,
  clearPreparedJourney,
  loadPreparedCall,
  loadPreparedJourney,
  savePreparedCall,
  savePreparedJourney,
} from './preparedAnswer'

afterEach(() => window.localStorage.clear())

describe('a prepared call survives sign-in in this browser', () => {
  it('keeps a prepared investigation call by investigation', () => {
    savePreparedCall('inv-1', {decision: 'merge', note: 'direct await'})
    expect(loadPreparedCall('inv-1')).toEqual({decision: 'merge', note: 'direct await'})
    clearPreparedCall('inv-1')
    expect(loadPreparedCall('inv-1')).toBeNull()
  })

  it('keeps a prepared journey call by case and refuses a malformed one', () => {
    const prepared = {direction: 'carry', note: 'Only with an owner', openedViews: ['caller'], elapsedMs: 9_000}
    savePreparedJourney('shield-keeps-worker', prepared)
    expect(loadPreparedJourney('shield-keeps-worker')).toEqual(prepared)
    expect(loadPreparedJourney('taskgroup-batch')).toBeNull()
    clearPreparedJourney('shield-keeps-worker')
    expect(loadPreparedJourney('shield-keeps-worker')).toBeNull()
    window.localStorage.setItem('licode.prepared-journey.taskgroup-batch', '{"direction": 3, "note": ""}')
    expect(loadPreparedJourney('taskgroup-batch')).toBeNull()
  })
})
