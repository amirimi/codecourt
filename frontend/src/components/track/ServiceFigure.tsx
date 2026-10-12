import type {Track} from '../../types'

/** The four parts every case in the track reuses, each by one line of its code, in the order a request passes through them. */
export function ServiceFigure({track}: {track: Track}) {
  return (
    <figure className="track-service" aria-labelledby="track-service-title">
      <figcaption className="eyebrow" id="track-service-title">
        The service · {track.repository}
      </figcaption>
      <ol className="track-service-parts tool-band" aria-labelledby="track-service-title" tabIndex={0}>
        {track.service.map((part) => (
          <li key={part.name}>
            <span className="track-service-name">{part.name}</span>
            <code className="track-service-signature">{part.signature}</code>
          </li>
        ))}
      </ol>
    </figure>
  )
}
