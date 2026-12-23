import type {IllustrationScene, Journey, JourneyAttempt, JourneyCase, JourneyIllustration, JourneyProgress, JourneyUnwind} from '../../types'

/** Small, realistic journey data for component tests, shaped like the case payloads the server sends. */

export const DRAWING =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><title>Two parts</title>' +
  '<defs><marker id="arrow" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="6" markerHeight="6" orient="auto">' +
  '<path class="wire-head" d="M0,0 L6,3 L0,6 z"/></marker></defs>' +
  '<g id="r1" class="node"><rect x="0" y="0" width="40" height="20"/><text class="label" x="2" y="12">Request 1</text></g>' +
  '<path id="w-r1" class="wire" d="M20,20 L20,40" marker-end="url(#arrow)"/>' +
  '<g id="ctx" class="node"><rect x="0" y="40" width="40" height="20"/><text class="label" x="2" y="52">Context</text>' +
  '<text id="ctx-cert" class="detail" x="2" y="58">holds client.pem</text></g></svg>'

function litAt(index: number) {
  if (index === 0) return ['r1']
  return ['r1', 'w-r1', 'ctx']
}

export function aScene(key: string, steps: number): IllustrationScene {
  return {
    key,
    label: `Scene ${key}`,
    hide: ['ctx-cert'],
    steps: Array.from({length: steps}, (_, index) => ({
      title: `Step ${index + 1} of ${key}`,
      text: `What step ${index + 1} shows.`,
      cite: {kind: 'diff', path: 'src/requests/adapters.py', side: 'new', line: 25 + index},
      lit: litAt(index),
      warn: [],
    })),
  }
}

export function anIllustration(): JourneyIllustration {
  return {label: 'How a request reaches its context', svg: DRAWING, scenes: [aScene('before', 2), aScene('after', 3)]}
}

export function aTrack(): Journey {
  return {
    key: 'requests-credentials',
    title: 'Where credentials go',
    page_title: 'Where credentials go · CodeCourt',
    repository: 'psf/requests',
    language: 'Python',
    language_page: {label: 'Python code review', url: '/python-code-review'},
    destination: 'Follow credentials to the server that receives them.',
    introduction: 'Four real changes.',
    url: '/journeys/requests-credentials',
    service: [],
    next_step: {label: 'Choose another journey', url: '/journeys', note: ''},
  }
}

export function aTrackCase(): JourneyCase {
  return {
    key: 'shared-ssl-context',
    position: 1,
    title: 'Avoid reloading root certificates',
    page_title: 'Requests: avoid reloading root certificates · CodeCourt',
    topic: 'TLS client certificates',
    situation: 'Loading the CA bundle is slow.',
    repository: 'psf/requests',
    language: 'Python',
    introduction: {
      question: null,
      heading: 'Avoid reloading root certificates',
      situation: 'Loading the CA bundle is slow.',
      area: 'TLS',
      context: null,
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
    views: [{key: 'urllib3', label: 'urllib3', path: 'urllib3/util/ssl_.py', language: 'python', source: 'pass\n', kind: 'library'}],
    illustration: anIllustration(),
    patch: '',
    file_count: 1,
    additions: 28,
    deletions: 18,
  }
}

export function aProgress(): JourneyProgress {
  return {
    total: 4,
    completed: 1,
    finished: false,
    streak: 1,
    next: {key: 'netrc-hostname-lookup', position: 2, title: 'Netrc', url: '/cases/netrc-hostname-lookup'},
    steps: [],
  }
}

function adaptedUnwind(): JourneyUnwind {
  return {
    heading: 'Merged, then reverted',
    outcome: 'merged_then_reverted',
    checked_through: '2026-09-21',
    illustration: DRAWING,
    events: [
      {
        date: '2024-05-20',
        kind: 'released',
        tab: 'The change ships',
        title: 'Reuse enters the default path.',
        text: 'Requests 2.32.0 ships the shared context.',
        aside: null,
        cites: [],
        scene: null,
        sources: [
          {
            label: 'Release notes',
            url: 'https://github.com/psf/requests/blob/main/HISTORY.md#2320-2024-05-20',
            quote: '`verify=True` now reuses a global SSLContext.',
            kind: 'release_notes',
          },
        ],
      },
      {
        date: '2024-05-29',
        kind: 'broke',
        tab: 'A certificate crosses over',
        title: 'Client certificates change the picture.',
        text: 'Issue 6726 reports sessions colliding.',
        aside: 'Requests passes only `cert_file` in `pool_kwargs`.',
        scene: {...aScene('certificate', 2), hide: [], steps: aScene('certificate', 2).steps.map((step) => ({...step, warn: ['ctx', 'ctx-cert']}))},
        cites: [
          {kind: 'diff', path: 'src/requests/adapters.py', side: 'new', line: 25},
          {kind: 'view', view: 'urllib3', line: 17},
        ],
        sources: [
          {label: 'Issue 6726', url: 'https://github.com/psf/requests/issues/6726', quote: 'urllib3 will load the cert into the SSL context.', kind: 'issue'},
          {
            label: 'February 2025 report',
            url: 'https://github.com/psf/requests/issues/6726#issuecomment-2630592379',
            quote: 'Once a client certificate has been passed, it keeps being used in subsequent calls.',
            kind: 'issue',
          },
        ],
      },
    ],
  }
}

export function authoredUnwind(): JourneyUnwind {
  return {
    heading: 'What this code does',
    outcome: 'authored',
    checked_through: null,
    illustration: null,
    events: [
      {
        date: null,
        kind: null,
        tab: null,
        title: 'The worker outlives its request.',
        text: '`asyncio.shield` stops the cancellation.',
        aside: null,
        scene: null,
        cites: [{kind: 'diff', path: 'service/inference.py', side: 'new', line: 7}],
        sources: [
          {
            label: 'asyncio.shield in the Python documentation',
            url: 'https://docs.python.org/3/',
            quote: 'From the point of view of something(), the cancellation did not happen.',
            kind: 'documentation',
          },
        ],
      },
    ],
  }
}

export function anAttempt(overrides: Partial<JourneyAttempt> = {}): JourneyAttempt {
  return {
    id: 'attempt-1',
    seen: true,
    direction: 'narrow',
    direction_label: 'Limit who shares a context',
    note: null,
    echo: 'A maintainer drafted a version of this on 29 May 2024, and it never shipped.',
    taken: {key: 'keep', label: 'Keep the original behavior', heading: 'What the project did'},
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
