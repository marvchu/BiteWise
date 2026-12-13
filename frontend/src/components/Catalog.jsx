import { Rail } from './Browse.jsx'
import { useEffect, useState } from 'react'

const options = {
  kind: [
    'All food',
    ['meal', 'Complete meals'],
    ['side', 'Sides'],
    ['snack', 'Snacks'],
    ['beverage', 'Drinks'],
  ],
  special: [
    'All locations',
    ['any', 'With specials'],
    ['student_discount', 'Student discounts'],
    ['happy_hour', 'Happy hour'],
    ['free_item', 'Free item offers'],
  ],
  channel: [
    'Pickup or dine-in',
    ['pickup', 'Pickup'],
    ['dine_in', 'Dine-in'],
    ['delivery', 'Delivery menu'],
  ],
  verified_days: ['Any recent check', ['1', 'Checked today (24h)'], ['7', 'Checked this week']],
  max_miles: [
    'Any distance',
    ['0.5', 'Within ½ mile'],
    ['1', 'Within a mile'],
    ['2', 'Within 2 miles'],
  ],
}

export function CatalogFilters({ filters, setFilters, located, primary = false }) {
  if (primary)
    return (
      <select
        className="chip"
        aria-label="All food"
        value={filters.kind || ''}
        onChange={(e) => setFilters({ ...filters, kind: e.target.value })}
      >
        <option value="">All food</option>
        {options.kind.slice(1).map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
    )
  return (
    <div className="filter-strip secondary">
      {Object.entries(options).map(([name, [label, ...values]]) =>
        name === 'kind' || (name === 'max_miles' && !located) ? null : (
          <select
            className="chip"
            key={name}
            aria-label={label}
            value={filters[name] || ''}
            onChange={(event) => setFilters({ ...filters, [name]: event.target.value })}
          >
            <option value="">{label}</option>
            {values.map(([v, text]) => (
              <option value={v} key={v}>
                {text}
              </option>
            ))}
          </select>
        ),
      )}
      {['open_now', 'reliability'].map((key) => (
        <button
          key={key}
          type="button"
          aria-pressed={Boolean(filters[key])}
          className={'chip' + (filters[key] ? ' active' : '')}
          onClick={() =>
            setFilters({
              ...filters,
              [key]: filters[key] ? '' : key === 'open_now' ? 'true' : 'official',
            })
          }
        >
          {key === 'open_now' ? 'Open now' : 'Official sources'}
        </button>
      ))}
    </div>
  )
}

export function EvidenceLine({ item }) {
  if (!item?.last_checked) return null
  const source = item.source_type.replaceAll('_', ' ')
  return (
    <div className="evidence-line">
      <p>
        {item.source_url ? (
          <a href={item.source_url} rel="noreferrer" target="_blank">
            {source}
          </a>
        ) : (
          source
        )}
        {' · '}
        {item.verification_status.replaceAll('_', ' ')} · Checked{' '}
        {new Date(item.last_checked).toLocaleDateString()}
      </p>
      <p>
        {item.restrictions} {item.conflicting_sources ? 'Other sources disagree. ' : ''}Availability
        unconfirmed.
      </p>
    </div>
  )
}

export function Announcements({ title, records, empty }) {
  const [time, setTime] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setTime(Date.now()), 15000)
    return () => clearInterval(timer)
  }, [])
  const visible = records.filter(
    (r) => Date.parse(r.ends_at) > time && Date.parse(r.last_checked) + 7 * 86400000 > time,
  )
  if (!visible.length)
    return empty ? (
      <div className="empty-state">
        <h2>{empty}</h2>
        <p>
          <a href="/contribute">Share a food tip</a>
        </p>
      </div>
    ) : null
  return (
    <Rail title={title}>
      {visible.map((r) => (
        <article className="notice-row" key={r.id}>
          <h3>
            {r.title}
            {r.price_cents != null ? ' · $' + (r.price_cents / 100).toFixed(2) : ''}
          </h3>
          <p>
            {r.restaurant_name || r.host_name} · {r.address || r.location_name}{' '}
            {r.channel?.replaceAll('_', ' ')}
          </p>
          <p>
            {new Date(r.starts_at).toLocaleString()} – {new Date(r.ends_at).toLocaleString()}
          </p>
          <EvidenceLine item={r} />
        </article>
      ))}
    </Rail>
  )
}
