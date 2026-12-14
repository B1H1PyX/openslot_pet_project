type Props = { title: string; hint?: string }

export function PlaceholderPage({ title, hint }: Props) {
  return (
    <div className="stack">
      <h1>{title}</h1>
      <div className="card">
        <p className="muted">
          {hint || 'Сторінка в розробці. Зараз доступний онлайн-запис для майстрів.'}
        </p>
        <a className="btn" href="/app/services">
          До послуг
        </a>
      </div>
    </div>
  )
}
