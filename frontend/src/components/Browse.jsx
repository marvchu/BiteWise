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
  CookingPot,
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

function TacoIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" strokeLinejoin="round">
      <path d="M4 19Q1 18 2 13Q1 9 5 9Q4 5 9 6Q11 2 16 7M4 19Q8 4 16 7Q21 8 22 19Z" />
      <path d="M10 15h2m2-4h2m1 5h2" />
    </svg>
  )
}
function BurritoIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" strokeLinejoin="round">
      <path d="M3 15L14 3Q22 1 22 10L10 22L5 21Z" />
      <path d="M9 9L13 19M13 5Q13 11 20 12M6 12L11 14" />
    </svg>
  )
}
const foods = [
  ['Bowls', 'bowl', CookingPot],
  ['Tacos', 'taco', TacoIcon],
  ['Breakfast', 'breakfast', EggFried],
  ['Burgers', 'burger', Hamburger],
  ['Sandwiches', 'sandwich', Sandwich],
  ['Burritos', 'burrito', BurritoIcon],
  ['Salads', 'salad', Salad],
  ['Noodles', 'noodle', Soup],
  ['Coffee', 'coffee', Coffee],

  ['Seafood', 'seafood', Fish],
  ['Ice cream', 'ice cream', IceCreamBowl],
  ['Pizza', 'pizza', Pizza],
  ['Steak', 'steak', Beef],
  ['Dessert', 'dessert', CakeSlice],
]
export function FoodShortcuts({ search, selected }) {
  return (
    <Rail title="Food categories" compact>
      {foods.map(([label, term, Icon]) => (
        <button
          key={term}
          className="shortcut"
          aria-pressed={selected === term}
          onClick={() => search(selected === term ? '' : term)}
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
