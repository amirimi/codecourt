import {afterEach, describe, expect, it} from 'vitest'
import {
  clearPrepared,
  clearPreparedCall,
  clearPreparedTrack,
  loadPrepared,
  loadPreparedCall,
  loadPreparedTrack,
  savePrepared,
  savePreparedCall,
  savePreparedTrack,
} from './preparedAnswer'

afterEach(() => window.localStorage.clear())

describe('a prepared answer survives sign-in in this browser', () => {
  it('keeps the answer, reason, confidence, evidence, opened context and elapsed time for its case only', () => {
    const answer = {
      decision: 'request_changes' as const,
      reason: 'lock released early',
      confidence: 4,
      selectedLines: [{path: 'a.go', side: 'new' as const, line: 3}],
      openedContexts: ['caller'],
      elapsedMs: 42_000,
    }
    savePrepared('grpc-change', answer)
    expect(loadPrepared('grpc-change')).toEqual(answer)
    expect(loadPrepared('other-change')).toBeNull()
    clearPrepared('grpc-change')
    expect(loadPrepared('grpc-change')).toBeNull()
  })

  it('ignores a stored value that is not a prepared answer', () => {
    window.localStorage.setItem('licode.prepared.grpc-change', '{"decision": "ship it"}')
    expect(loadPrepared('grpc-change')).toBeNull()
    window.localStorage.setItem('licode.prepared.grpc-change', 'not json')
    expect(loadPrepared('grpc-change')).toBeNull()
  })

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
