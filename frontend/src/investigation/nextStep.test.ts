import {describe, expect, it} from 'vitest'
import type {Investigation, InvestigationRun, ObservedVersion} from '../types'
import {canKeep, requestPhrase, versionsSentence} from './describe'
import {nextStep} from './nextStep'

const waiting: ObservedVersion = {
  status: 'observed',
  request: 'cancelled',
  worker_at_request_end: 'still waiting',
  worker: 'still waiting',
  worker_received_cancellation: false,
  tasks_alive_before_cleanup: 1,
  trace_before_cleanup: ['worker started', 'request cancelled'],
  cleanup: {tasks_cancelled: 1, tasks_still_pending: 0},
}
const cancelled: ObservedVersion = {...waiting, worker_at_request_end: 'cancelled', worker: 'cancelled'}
const answered: ObservedVersion = {...waiting, request: 'completed', value: 'answer', worker_at_request_end: 'completed', worker: 'completed'}

function run(overrides: Partial<InvestigationRun>): InvestigationRun {
  return {
    seq: 2,
    number: 1,
    id: 'run',
    check: 'cancel',
    check_label: 'Cancel after the worker starts',
    at: '2026-09-28T12:00:00+00:00',
    duration_ms: 210,
    snapshot_short: '1a2b3c4',
    edited: false,
    environment_label: 'CPython 3.12.11',
    stale_reasons: [],
    command: 'python3 -I check.py',
    limits: {},
    outcome: {status: 'completed', versions: {proposed: waiting, comparison: cancelled}},
    interpretation: {status: 'contradicted', reason: 'When the request finished, its worker was still waiting.', versions_differ: true, requirement: 'differs', scope: 'scope'},
    kept_as: null,
    ...overrides,
  }
}

function investigation(overrides: Partial<Investigation>): Investigation {
  return {
    id: 'investigation',
    case_key: 'inference-request-cancellation',
    created_at: '2026-09-28T12:00:00+00:00',
    last_seq: 0,
    current: {
      snapshot: 'x',
      snapshot_short: '1a2b3c4',
      fixture_short: 'f',
      edited: false,
      source: '',
      environment: {implementation: 'CPython', python: '3.12.11', platform: 'linux', label: 'CPython 3.12.11'},
    },
    change: null,
    prediction: null,
    revisions: [],
    edits: [],
    runs: [],
    decisions: [],
    kept: [],
    ...overrides,
  }
}

const skipped = {skipped: true as const, seq: 1, at: '2026-09-28T12:00:00+00:00'}
const call = {seq: 4, decision: 'request_changes' as const, label: 'Request changes', note: null, at: ''}

describe('the next useful action', () => {
  it('asks for a prediction first, and offers the skip in the same breath', () => {
    expect(nextStep(investigation({}))).toEqual({
      target: 'prediction',
      text: 'Say what you expect the worker to do, or skip the prediction.',
    })
  })

  it('points at the checks once the prediction is settled either way', () => {
    expect(nextStep(investigation({prediction: skipped})).target).toBe('checks')
  })

  it('says a normal-completion run leaves the question open', () => {
    const normal = run({check: 'normal', outcome: {status: 'completed', versions: {proposed: answered, comparison: answered}}, interpretation: {status: 'unresolved', reason: '', versions_differ: false, requirement: 'no_bearing', scope: ''}})
    expect(nextStep(investigation({prediction: skipped, runs: [normal]}))).toEqual({
      target: 'checks',
      text: 'Nothing on this snapshot has cancelled the request yet. Run the check that does.',
    })
  })

  it('sends the engineer to the observation after an execution failure', () => {
    const failed = run({outcome: {status: 'harness_failure', kind: 'timeout', detail: 'stopped', exit_status: null, stderr: ''}, interpretation: {status: 'unresolved', reason: '', versions_differ: null, requirement: 'no_bearing', scope: ''}})
    expect(nextStep(investigation({prediction: skipped, runs: [failed]})).target).toBe('observation')
  })

  it('asks for a rerun when every run belongs to an earlier snapshot', () => {
    const stale = run({stale_reasons: ['The code under review changed after this run.']})
    expect(nextStep(investigation({prediction: skipped, runs: [stale]}))).toEqual({
      target: 'checks',
      text: 'Your runs belong to an earlier snapshot. Run a check on this one.',
    })
  })

  it('moves from a settled observation to the call, then to keeping the check', () => {
    expect(nextStep(investigation({prediction: skipped, runs: [run({})]})).target).toBe('call')
    expect(nextStep(investigation({prediction: skipped, runs: [run({})], decisions: [call]})).target).toBe('keep')
    expect(nextStep(investigation({prediction: skipped, runs: [run({kept_as: 'check'})], decisions: [call]})).target).toBe('kept')
  })
})

describe('observation wording', () => {
  it('names what each version did without grading it', () => {
    expect(requestPhrase(answered)).toBe('Returned “answer”')
    expect(requestPhrase({...waiting, request: 'raised', error: "NameError: name 'tsk' is not defined"})).toBe("Raised NameError: name 'tsk' is not defined")
    expect(requestPhrase({status: 'incomplete', reason: 'did not finish within 2.0 s'})).toBe('Did not finish within 2.0 s')
  })

  it('says when a check cannot separate the versions', () => {
    expect(versionsSentence(run({interpretation: {status: 'unresolved', reason: '', versions_differ: false, requirement: 'no_bearing', scope: ''}}))).toBe(
      'Both versions behave the same here, so this check does not separate them.',
    )
  })

  it('keeps only current, completed, unkept runs', () => {
    expect(canKeep(run({}))).toBe(true)
    expect(canKeep(run({stale_reasons: ['changed']}))).toBe(false)
    expect(canKeep(run({kept_as: 'check'}))).toBe(false)
  })
})
