import {afterEach, describe, expect, it} from 'vitest'
import {clearPrepared, clearPreparedCall, loadPrepared, loadPreparedCall, savePrepared, savePreparedCall} from './preparedAnswer'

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
})
