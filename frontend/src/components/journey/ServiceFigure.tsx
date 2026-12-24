import type {Service} from '../../types'

/** The parts every case in the journey reuses, each by one line of its code, in the order a request passes through them. */
export function ServiceFigure({service}: {service: Service}) {
  return (
    <figure className="journey-service" aria-labelledby="journey-service-title">
      <figcaption className="eyebrow" id="journey-service-title">
        The service · {service.repository}
      </figcaption>
      <ol className="journey-service-parts tool-band" aria-labelledby="journey-service-title" tabIndex={0}>
        {service.parts.map((part) => (
          <li key={part.name}>
            <span className="journey-service-name">{part.name}</span>
            <code className="journey-service-signature">{part.signature}</code>
          </li>
        ))}
      </ol>
    </figure>
  )
}
