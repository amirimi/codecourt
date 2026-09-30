import {describe, expect, it} from 'vitest'
import type {Investigation, InvestigationCase, InvestigationRun, ReviewCallRecord} from '../types'
import {canKeep, versionsSentence} from './describe'
import {nextStep} from './nextStep'

const observed = {status: 'observed' as const}

function run(overrides: Partial<InvestigationRun>): InvestigationRun {
  return {
    seq: 2,
    number: 1,
    id: 'run',
    check: 'settling',
    check_label: 'Settling check',
    settles: true,
    at: '2026-09-28T12:00:00+00:00',
    duration_ms: 210,
    snapshot_short: '1a2b3c4',
    snapshot: 'proposed 1a2b3c4',
    edited: false,
    executed_source: 'def f(): pass\n',
    execution: {
      where: 'browser',
      label: 'Observed in your browser · Pyodide 314.0.7 (CPython 3.14.2)',
      limits: ['10 s wall clock', '64 KiB of stdout and 64 KiB of stderr'],
      command: null,
      note: null,
    },
    stale_reasons: [],
    outcome: {status: 'completed', versions: {proposed: observed, comparison: observed}, table: [], trace: {proposed: [], comparison: []}},
    interpretation: {status: 'contradicted', reason: 'It differed.', versions_differ: true, requirement: 'differs', scope: 'scope'},
    kept_as: null,
    ...overrides,
  }
}

const unresolved = {status: 'unresolved' as const, reason: '', versions_differ: false, requirement: 'no_bearing' as const, scope: ''}

function investigation(overrides: Partial<Investigation>): Investigation {
  return {
    id: 'investigation',
    case_key: 'case',
    created_at: '2026-09-28T12:00:00+00:00',
    last_seq: 0,
    url: '/investigate/case?investigation=investigation',
    view: {seq: 0, identity: {snapshot: 'x', comparison: 'y', fixture: 'f', environment: {implementation: 'CPython', python: '3.12.11', platform: 'linux'}}},
    current: {
      snapshot: 'x',
      snapshot_short: '1a2b3c4',
      snapshot_label: 'proposed 1a2b3c4',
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
    call: {status: 'none', call: null, newer_evidence_runs: []},
    kept: [],
    earlier: [],
    ...overrides,
  }
}

const investigationCase: InvestigationCase = {
  key: 'case',
  title: 'A case',
  repository: 'example/service',
  provenance_label: 'Authored example',
  provenance_note: '',
  purpose: '',
  language: 'Python',
  reviewed_path: 'service/module.py',
  function: 'f',
  question: 'Does it hold?',
  claim: 'It holds.',
  assumption: '',
  requirement: {id: 'R1', text: 'A requirement.', source: 'REQ.md'},
  comparison_label: 'The version before.',
  comparison_short: 'before',
  predictions: [],
  confidence_labels: {},
  checks: [],
  views: [],
  limitations: [],
  proposed_source: '',
  base_source: '',
  rehearsal: {motif_name: '', archive_url: ''},
}
const skipped = {skipped: true as const, seq: 1, snapshot: 'proposed 1a2b3c4', on_current_snapshot: true, at: ''}
const merge: ReviewCallRecord = {
  seq: 4,
  decision: 'merge',
  label: 'Merge',
  note: null,
  snapshot: 'edited 9f9f9f9',
  covers_current: false,
  reasons: ['The code under review changed after this call.'],
  basis: 'recorded',
  evidence_runs: [],
  at: '',
}

describe('the next useful action', () => {
  it('asks for a prediction first, and offers the skip in the same breath', () => {
    expect(nextStep(investigation({}), investigationCase)).toEqual({
      target: 'prediction',
      text: 'Answer the question before any check runs, or skip the prediction.',
      action: null,
    })
  })

  it('says a run that cannot settle the question leaves it open', () => {
    const repeat = run({settles: false, interpretation: unresolved})
    expect(nextStep(investigation({prediction: skipped, runs: [repeat]}), investigationCase).text).toBe(
      'No run on this code has settled the question yet. Choose a check that could.',
    )
  })

  it('sends the engineer to the observation after an execution failure', () => {
    const failed = run({outcome: {status: 'harness_failure', kind: 'timeout', detail: 'stopped', exit_status: null, stderr: ''}, interpretation: unresolved})
    expect(nextStep(investigation({prediction: skipped, runs: [failed]}), investigationCase).target).toBe('observation')
  })

  it('asks for a rerun when every run belongs to earlier code', () => {
    const stale = run({stale_reasons: ['The code under review changed after this run.']})
    expect(nextStep(investigation({prediction: skipped, runs: [stale]}), investigationCase).text).toBe(
      'Your runs belong to earlier code. Run a check on this snapshot.',
    )
  })

  it('offers reaffirmation as a direct action when the call covers earlier code', () => {
    const step = nextStep(
      investigation({prediction: skipped, runs: [run({})], decisions: [merge], call: {status: 'needs_reaffirmation', call: 4, newer_evidence_runs: []}}),
      investigationCase,
    )
    expect(step.action).toEqual({kind: 'reaffirm', label: 'Reaffirm Merge'})
    expect(step.text).toBe('Your Merge call covers earlier code. Reaffirm it for this snapshot or choose again.')
  })

  it('moves from a settled observation to the call, then offers keeping the run directly', () => {
    expect(nextStep(investigation({prediction: skipped, runs: [run({})]}), investigationCase).text).toBe(
      'Set the observation against R1, then make your call.',
    )
    const current = {status: 'current' as const, call: 4, newer_evidence_runs: []}
    const decided = {...merge, covers_current: true, reasons: []}
    expect(nextStep(investigation({prediction: skipped, runs: [run({})], decisions: [decided], call: current}), investigationCase).action).toEqual({
      kind: 'keep',
      run: 2,
      label: 'Keep run 1',
    })
    expect(
      nextStep(investigation({prediction: skipped, runs: [run({kept_as: 'check'})], decisions: [decided], call: current}), investigationCase).target,
    ).toBe('kept')
  })
})

describe('observation wording', () => {
  it('says when a check cannot separate the versions', () => {
    expect(versionsSentence(run({interpretation: unresolved}))).toBe(
      'Both versions behave the same on what the question asks, so this check does not separate them.',
    )
  })

  it('keeps only current, completed, unkept runs', () => {
    expect(canKeep(run({}))).toBe(true)
    expect(canKeep(run({stale_reasons: ['changed']}))).toBe(false)
    expect(canKeep(run({kept_as: 'check'}))).toBe(false)
  })
})
