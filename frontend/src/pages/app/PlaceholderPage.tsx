import { Link } from 'react-router-dom'

type Props = { title: string; hint?: string }

export function PlaceholderPage({ title, hint }: Props) {
  return (
    <div className="stack">
      <h1>{title}</h1>
      <div className="card">
        <p className="muted">
          {hint || 'Сторінка в розробці. Зараз доступний онлайн-запис для майстрів.'}
        </p>
        <Link className="btn" to="/app/services">
          До послуг
        </Link>
      </div>
    </div>
  )
}
