import type {InvestigationCase} from '../../types'

interface Props {
  investigationCase: InvestigationCase
  onShowView: (view: string) => void
}

export function QuestionCard({investigationCase, onShowView}: Props) {
  return (
    <section className="question-card" aria-labelledby="question-heading">
      <p className="rail-heading" id="question-heading">
        The question
      </p>
      <div>
        <p className="question-text">{investigationCase.question}</p>
        <p className="question-meta">
          <b>Assumes</b> {investigationCase.assumption}{' '}
          <button type="button" className="link-button" onClick={() => onShowView('caller')}>
            View caller
          </button>
        </p>
      </div>
    </section>
  )
}
