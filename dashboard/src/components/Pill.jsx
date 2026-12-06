// Status pill: tone color + icon + text label, so status is never color alone.
export default function Pill({ tone = 'neutral', icon, children, ...rest }) {
  return (
    <span className={`ct-pill ct-pill--${tone}`} {...rest}>
      {icon && (
        <span className="ct-pill__icon" aria-hidden="true">
          {icon}
        </span>
      )}
      {children}
    </span>
  )
}
