import type {Track} from '../../types'

/** The four names every case in the track reuses, in the order a request passes through them. */
export function ServiceFigure({track}: {track: Track}) {
  return (
    <figure className="track-service" aria-labelledby="track-service-title">
      <figcaption className="eyebrow" id="track-service-title">
        The service · {track.repository}
      </figcaption>
      <ol className="track-service-parts">
        {track.service.map((part) => (
          <li key={part.name}>
            <code className="track-service-name">{part.name}</code>
            <span className="track-service-role">{part.role}</span>
          </li>
        ))}
      </ol>
    </figure>
  )
}
