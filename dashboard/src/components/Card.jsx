export default function Card({ title, actions, children, ...rest }) {
  return (
    <section className="ct-card" {...rest}>
      {(title || actions) && (
        <header className="ct-row" style={{ justifyContent: 'space-between' }}>
          {title && <h2 className="ct-card__title">{title}</h2>}
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}
