import {afterEach, describe, expect, it} from 'vitest'
import {
  clearPreparedCall,
  clearPreparedTrack,
  loadPreparedCall,
  loadPreparedTrack,
  savePreparedCall,
  savePreparedTrack,
} from './preparedAnswer'

afterEach(() => window.localStorage.clear())

describe('a prepared call survives sign-in in this browser', () => {
  it('keeps a prepared investigation call by investigation', () => {
    savePreparedCall('inv-1', {decision: 'merge', note: 'direct await'})
    expect(loadPreparedCall('inv-1')).toEqual({decision: 'merge', note: 'direct await'})
    clearPreparedCall('inv-1')
    expect(loadPreparedCall('inv-1')).toBeNull()
  })

  it('keeps a prepared track call by case and refuses a malformed one', () => {
    const prepared = {direction: 'carry', note: 'Only with an owner', openedViews: ['caller'], elapsedMs: 9_000}
    savePreparedTrack('shield-keeps-worker', prepared)
    expect(loadPreparedTrack('shield-keeps-worker')).toEqual(prepared)
    expect(loadPreparedTrack('taskgroup-batch')).toBeNull()
    clearPreparedTrack('shield-keeps-worker')
    expect(loadPreparedTrack('shield-keeps-worker')).toBeNull()
    window.localStorage.setItem('licode.prepared-track.taskgroup-batch', '{"direction": 3, "note": ""}')
    expect(loadPreparedTrack('taskgroup-batch')).toBeNull()
  })
})
