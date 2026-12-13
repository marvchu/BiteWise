import { useEffect, useRef, useState } from 'react'
import {
  Compass,
  Store,
  TicketPercent,
  Gift,
  ChevronRight,
  ChevronLeft,
  Pizza,
  Sandwich,
  Soup,
  Beef,
  Salad,
  Coffee,
  Hamburger,
  IceCreamBowl,
  Fish,
  Utensils,
  CakeSlice,
  EggFried,
} from 'lucide-react'

const destinations = [
  ['Discover', Compass],
  ['Restaurants', Store],
  ['Deals', TicketPercent],
  ['Free food', Gift],
]
export function Navigation({ page, navigate }) {
  return (
    <nav className="destinations" aria-label="Browse food">
      {destinations.map(([label, Icon]) => (
        <button
          key={label}
          aria-current={page === label ? 'page' : undefined}
          onClick={() => navigate(label)}
        >
          <Icon aria-hidden="true" />
          {label}
        </button>
      ))}
    </nav>
  )
}

export function Rail({ title, children, compact = false }) {
  const track = useRef(null)
  const [edges, setEdges] = useState({ start: true, end: true })
  useEffect(() => {
    const el = track.current
    function update() {
      const start = el.scrollLeft < 2
      const end = el.scrollLeft + el.clientWidth >= el.scrollWidth - 2
      setEdges((old) => (old.start === start && old.end === end ? old : { start, end }))
    }
    const observer = new ResizeObserver(update)
    observer.observe(el)
    for (const child of el.children) observer.observe(child)
    el.addEventListener('scroll', update)
    update()
    return () => {
      el.removeEventListener('scroll', update)
      observer.disconnect()
    }
  }, [children])
  function move(direction) {
    const el = track.current
    if (el.children.length < 2) return
    const stride = el.children[1].offsetLeft - el.children[0].offsetLeft
    el.scrollBy({ left: direction * stride * Math.max(1, Math.floor(el.clientWidth / stride)) })
  }
  const controls = !(edges.start && edges.end) && (
    <div className="rail-controls">
      <button
        type="button"
        disabled={edges.start}
        aria-label={'Previous ' + title}
        onClick={() => move(-1)}
      >
        <ChevronLeft />
      </button>
      <button
        type="button"
        disabled={edges.end}
        aria-label={'Next ' + title}
        onClick={() => move(1)}
      >
        <ChevronRight />
      </button>
    </div>
  )
  return (
    <section className={compact ? 'shortcuts' : 'meal-section'} aria-label={title}>
      {!compact && (
        <div className="rail-title">
          <h2>{title}</h2>
          {controls}
        </div>
      )}
      <div className="rail" ref={track} tabIndex={0} role="group" aria-label={title}>
        {children}
      </div>
      {compact && controls}
    </section>
  )
}

const foods = [
  ['Bowls', 'bowl', Soup],
  ['Pizza', 'pizza', Pizza],
  ['Burgers', 'burger', Hamburger],
  ['Sandwiches', 'sandwich', Sandwich],
  ['Salads', 'salad', Salad],
  ['Coffee', 'coffee', Coffee],
  ['Breakfast', 'breakfast', EggFried],
  ['Seafood', 'seafood', Fish],
  ['Ice cream', 'ice cream', IceCreamBowl],
  ['Steak', 'steak', Beef],
  ['Dessert', 'dessert', CakeSlice],
  ['Noodles', 'noodle', Utensils],
]
export function FoodShortcuts({ search, selected }) {
  return (
    <Rail title="Food categories" compact>
      {foods.map(([label, term, Icon]) => (
        <button
          key={term}
          className="shortcut"
          aria-pressed={selected === term}
          onClick={() => search(term)}
        >
          <span>
            <Icon aria-hidden="true" />
          </span>
          {label}
        </button>
      ))}
    </Rail>
  )
}
