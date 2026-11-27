import { buttonVariants } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

type PlaceholderViewProps = {
  title: string
  description: string
  backHref?: string
}

export function PlaceholderView({ title, description, backHref = '#/projects' }: PlaceholderViewProps) {
  return (
    <div className="view-container">
      <header className="page-header">
        <h1>{title}</h1>
        <p className="lede">{description}</p>
      </header>
      <Card>
        <CardContent className="flex flex-col gap-2">
          <p>This view is under development.</p>
          <a
            href={backHref}
            className={buttonVariants({ variant: 'link', size: 'sm', className: 'px-0' })}
          >
            &larr; Go back
          </a>
        </CardContent>
      </Card>
    </div>
  )
}
