type PlaceholderViewProps = {
  title: string
  description: string
  backHref?: string
}

export function PlaceholderView({ title, description, backHref = '#/projects' }: PlaceholderViewProps) {
  return (
    <div className="view-container">
      <header className="page-header">
        <span className="eyebrow">Studio</span>
        <h1>{title}</h1>
        <p className="lede">{description}</p>
      </header>
      <div className="panel">
        <p>This view will be implemented in subsequent issues.</p>
        <p style={{ marginTop: '1rem' }}>
          <a href={backHref}>&larr; Return to safety</a>
        </p>
      </div>
    </div>
  )
}
