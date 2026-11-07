import type {Track, TrackAttempt, TrackCase, TrackProgress, TrackUnwind} from '../../types'

/** Small, realistic track data for component tests, shaped like the case payloads the server sends. */

export function aTrack(): Track {
  return {
    key: 'requests-credentials',
    title: 'Where credentials go',
    repository: 'psf/requests',
    language: 'Python',
    destination: 'Follow credentials to the server that receives them.',
    introduction: 'Four real changes.',
    url: '/tracks/requests-credentials',
    service: [],
    next_step: {label: 'Investigate', url: '/investigate', note: ''},
  }
}

export function aTrackCase(): TrackCase {
  return {
    key: 'shared-ssl-context',
    position: 1,
    title: 'Avoid reloading root certificates',
    topic: 'TLS client certificates',
    situation: 'Loading the CA bundle is slow.',
    question: 'Would you approve this change?',
    repository: 'psf/requests',
    language: 'Python',
    introduction: {
      question: null,
      heading: 'Avoid reloading root certificates',
      situation: 'Loading the CA bundle is slow.',
      area: 'TLS',
      background: null,
      language: 'Python',
      file_count: 1,
      changed_lines: 46,
      project: 'psf/requests',
      version_context: null,
      original_title: 'Avoid reloading root certificates',
    },
    directions: [
      {key: 'carry', label: 'Carry the proposed change', detail: 'One context for every `verify=True` request.'},
      {key: 'narrow', label: 'Limit who shares a context', detail: 'Reuse it for some callers, not all.'},
      {key: 'keep', label: 'Keep the original behavior', detail: 'Accept repeated setup for now.'},
      {key: 'hold', label: 'Hold, or take another approach', detail: 'Neither settles my concern.'},
    ],
    views: [{key: 'urllib3', label: 'urllib3', path: 'urllib3/util/ssl_.py', language: 'python', source: 'pass\n'}],
    patch: '',
    file_count: 1,
    additions: 28,
    deletions: 18,
  }
}

export function aProgress(): TrackProgress {
  return {
    total: 4,
    completed: 1,
    finished: false,
    streak: 1,
    next: {key: 'netrc-hostname-lookup', position: 2, title: 'Netrc', url: '/cases/netrc-hostname-lookup'},
    steps: [],
  }
}

function adaptedUnwind(): TrackUnwind {
  return {
    heading: 'Merged, then reverted',
    checked_through: '2026-09-21',
    events: [
      {
        date: '2024-05-20',
        tab: 'The change ships',
        title: 'Reuse enters the default path.',
        text: 'Requests 2.32.0 ships the shared context.',
        aside: null,
        cites: [],
        sources: [
          {
            label: 'Read the release notes',
            url: 'https://github.com/psf/requests/blob/main/HISTORY.md#2320-2024-05-20',
            quote: '`verify=True` now reuses a global SSLContext.',
          },
        ],
      },
      {
        date: '2024-05-29',
        tab: 'A certificate crosses over',
        title: 'Client certificates change the picture.',
        text: 'Issue 6726 reports sessions colliding.',
        aside: 'Requests passes only `cert_file` in `pool_kwargs`.',
        cites: [
          {kind: 'diff', path: 'src/requests/adapters.py', side: 'new', line: 25},
          {kind: 'view', view: 'urllib3', line: 17},
        ],
        sources: [
          {label: 'Read issue 6726', url: 'https://github.com/psf/requests/issues/6726', quote: 'urllib3 will load the cert into the SSL context.'},
          {
            label: 'Read the February 2025 report',
            url: 'https://github.com/psf/requests/issues/6726#issuecomment-2630592379',
            quote: 'Once a client certificate has been passed, it keeps being used in subsequent calls.',
          },
        ],
      },
    ],
  }
}

export function authoredUnwind(): TrackUnwind {
  return {
    heading: 'What this code does',
    checked_through: null,
    events: [
      {
        date: null,
        tab: null,
        title: 'The worker outlives its request.',
        text: '`asyncio.shield` stops the cancellation.',
        aside: null,
        cites: [{kind: 'diff', path: 'service/inference.py', side: 'new', line: 7}],
        sources: [{label: 'asyncio.shield in the Python documentation', url: 'https://docs.python.org/3/', quote: 'From the point of view of something(), the cancellation did not happen.'}],
      },
    ],
  }
}

export function anAttempt(overrides: Partial<TrackAttempt> = {}): TrackAttempt {
  return {
    id: 'attempt-1',
    seen: true,
    direction: 'narrow',
    direction_label: 'Limit who shares a context',
    note: null,
    echo: 'A maintainer drafted a version of this on 29 May 2024, and it never shipped.',
    unwind: adaptedUnwind(),
    provenance: {
      kind: 'adapted',
      label: 'Adapted from a public change',
      note: 'Cut from `src/requests/adapters.py`.',
      link_label: 'psf/requests pull request 6667 · Files changed',
      link_url: 'https://github.com/psf/requests/pull/6667/files',
    },
    lesson: 'A context shared across a whole process must never be handed to code that changes it.',
    report: null,
    ...overrides,
  }
}
