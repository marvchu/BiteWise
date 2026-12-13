import { useFreshNotices } from '../hooks/useFreshNotices.js'
import { EvidenceLine } from './Catalog.jsx'
import { Rail } from './Browse.jsx'
import { MealArt } from './MealArt.jsx'
import { ArrowUpRight, Utensils, CalendarCheck, Store } from 'lucide-react'
import { Distance } from './Distance.jsx'
function formatPrice(price) {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
  }).format(price)
}

export function RestaurantResults({
  query,
  results,
  deals,
  error,
  retry,
  reset,
  hasSearched,
  onViewDetails,
}) {
  const active = useFreshNotices(deals)
  if (!hasSearched) return null

  return (
    <section className="search-results" aria-labelledby="search-results-title">
      <div className="section-heading">
        <h2 id="search-results-title">
          {query ? `Restaurants with “${query}”` : 'Restaurants in Berkeley'}
        </h2>
      </div>
      {error ? (
        <div className="empty-state" role="alert">
          {error} <button onClick={retry}>Try again</button>
        </div>
      ) : null}
      {!error && results.length === 0 ? (
        <div className="empty-state">
          <Utensils />
          <h3>No matches in Berkeley</h3>
          <p>Try a different dish or widen your budget.</p>
          <button onClick={reset}>Show all restaurants</button>
        </div>
      ) : null}
      {!error && results.length > 0 ? (
        <div className="restaurant-results-grid">
          {results.map((restaurant) => (
            <article
              className="restaurant-result"
              key={restaurant.id + '-' + restaurant.matching_items[0].location?.id}
            >
              <div>
                <h3>
                  <Store /> {restaurant.name}
                </h3>
                {restaurant.address ? <p>{restaurant.address}</p> : null}
                <Distance miles={restaurant.distance_miles} />
                {restaurant.matching_items[0].open_now != null && (
                  <p>{restaurant.matching_items[0].open_now ? 'Open now' : 'Closed now'}</p>
                )}
              </div>
              {active
                .filter(
                  (deal) =>
                    deal.restaurant_id === restaurant.id &&
                    deal.location_id != null &&
                    deal.location_id === restaurant.matching_items[0].location?.id,
                )
                .map((deal) => (
                  <details className="branch-offer" key={deal.id}>
                    <summary>{deal.title}</summary>
                    <p>Ends {new Date(deal.ends_at).toLocaleString()}</p>
                    <EvidenceLine item={deal} />
                  </details>
                ))}
              <strong className="result-price">
                {restaurant.matching_items.some((i) => i.verification_status === 'listed')
                  ? 'Listed from'
                  : 'From'}{' '}
                {formatPrice(restaurant.lowest_matching_price)}
              </strong>
              <div className="matching-items">
                {restaurant.matching_items.map((item) => (
                  <div className="matching-item" key={item.id}>
                    <button
                      className="details-button"
                      type="button"
                      data-meal-detail={item.id}
                      onClick={() => onViewDetails(item)}
                      aria-label={`View ${item.name} details`}
                    >
                      {item.name}
                    </button>
                    <strong>{formatPrice(item.price)}</strong>
                  </div>
                ))}
              </div>
            </article>
          ))}
        </div>
      ) : null}
    </section>
  )
}

function MealInfo({ meal }) {
  return (
    <div className="meal-identity">
      <p>
        {[
          meal.restaurant_name,
          meal.channel === 'unknown' ? null : meal.channel?.replaceAll('_', ' '),
          meal.kind !== 'meal' && meal.kind !== 'unknown' && meal.kind,
        ]
          .filter(Boolean)
          .join(' · ')}
      </p>
      <Distance miles={meal.distance_miles} />
      {meal.open_now != null && <p>{meal.open_now ? 'Open now' : 'Closed now'}</p>}
      {meal.conflicting_sources && <p>Prices vary by source</p>}
    </div>
  )
}

function Nutrition({ meal }) {
  return (
    <div className="nutrition">
      {meal.calories != null && (
        <span>
          <strong>{meal.calories}</strong> cal
        </span>
      )}
      {meal.calories_per_dollar != null && (
        <span>
          <strong>{meal.calories_per_dollar}</strong> cal/$
        </span>
      )}
    </div>
  )
}

function Price({ meal }) {
  return (
    <strong className="meal-price">
      {meal.price_max > meal.price ? 'From ' : ''}
      {formatPrice(meal.price)}
    </strong>
  )
}

function Details({ meal, onViewDetails }) {
  return (
    <button
      className="view"
      data-meal-detail={meal.id}
      onClick={() => onViewDetails(meal)}
      aria-label={'View ' + meal.name + ' details'}
    >
      View details <ArrowUpRight />
    </button>
  )
}

export function Skeleton() {
  return (
    <div className="skeleton" role="status" aria-label="Loading meals">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} />
      ))}
    </div>
  )
}

function MealCard({ meal, featured, onViewDetails }) {
  const checked = meal.last_checked && new Date(meal.last_checked)
  return (
    <article className="meal-card">
      <div className="meal-art">
        <MealArt meal={meal} />
        {featured && <span className="badge">{featured}</span>}
      </div>
      <div className="meal-copy">
        <div className="meal-top">
          <h3 title={meal.name} id={featured ? 'featured-title' : undefined}>
            {meal.name}
          </h3>
          <Price meal={meal} />
        </div>
        <MealInfo meal={meal} />
        <Nutrition meal={meal} />
      </div>
      <div className="meal-bottom">
        <span title={meal.restrictions || undefined}>
          {checked && <CalendarCheck />}
          {meal.verification_status === 'listed'
            ? 'Listed'
            : meal.verification_status?.replaceAll('_', ' ') || 'Checked'}
          {checked &&
            ' · ' + checked.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
        </span>
        <Details meal={meal} onViewDetails={onViewDetails} />
      </div>
    </article>
  )
}

function MealSection({ title, meals, highlight, onViewDetails }) {
  if (!meals.length) return null
  return (
    <Rail title={title}>
      {meals.slice(0, 32).map((meal, i) => (
        <MealCard
          key={meal.id}
          meal={meal}
          featured={i === 0 && highlight}
          onViewDetails={onViewDetails}
        />
      ))}
    </Rail>
  )
}

function distinctLocations(meals) {
  const seen = new Set()
  return meals.filter((meal) => {
    const key = meal.location?.id ?? meal.restaurant_id
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}

export function Discovery({ data, budget, sort, onViewDetails }) {
  const best = data.featured
  const over = budget && best.price > Number(budget)
  const all = data.feed?.length ? data.feed : data.meals_under_budget
  const eligible = all.filter((m) => !budget || m.price <= Number(budget))
  const affordable = eligible.filter((m) => m.price < 10 && m.kind === 'meal')
  const cheapFirst = !budget && sort === 'price' && affordable.some((m) => m.id === best.id)
  const primary = over
    ? [best]
    : [best, ...(cheapFirst ? affordable : eligible).filter((m) => m.id !== best.id)]
  const ids = new Set(primary.slice(0, 32).map((m) => m.id))
  const others = eligible.filter((m) => !ids.has(m.id))
  const nearby =
    sort === 'distance_miles'
      ? []
      : distinctLocations(
          eligible
            .filter((m) => m.distance_miles != null)
            .sort((a, b) => a.distance_miles - b.distance_miles),
        )
  const recent = distinctLocations(
    others
      .filter((m) => m.last_checked && Date.parse(m.last_checked) > Date.now() - 7 * 86400000)
      .sort((a, b) => Date.parse(b.last_checked) - Date.parse(a.last_checked)),
  )
  const title = over
    ? 'Closest to your budget'
    : cheapFirst
      ? 'Meals under $10'
      : budget
        ? 'Up to $' + budget
        : sort === 'distance_miles'
          ? 'Closest to you'
          : 'Around Berkeley'
  const highlight = over
    ? 'Above budget'
    : sort === 'distance_miles'
      ? 'Closest'
      : sort === 'recommended'
        ? 'Recommended'
        : best.verification_status === 'listed'
          ? 'Lowest listed price'
          : 'Lowest price'
  return (
    <>
      <MealSection
        meals={primary}
        title={title}
        highlight={highlight}
        onViewDetails={onViewDetails}
      />
      {nearby.length > 0 && (
        <MealSection meals={nearby} title="Nearby restaurants" onViewDetails={onViewDetails} />
      )}
      <MealSection
        meals={recent.filter((m) => !nearby.some((n) => n.id === m.id))}
        title="Recently checked menus"
        onViewDetails={onViewDetails}
      />
      <MealSection
        meals={others.filter((m) => ![...recent, ...nearby].some((n) => n.id === m.id))}
        title="More around Berkeley"
        onViewDetails={onViewDetails}
      />
    </>
  )
}

export function EmptyMeals({ filtered, onClear }) {
  return (
    <div className="empty-state" role="status">
      <Utensils />
      <h2>{filtered ? 'No food matches these filters' : 'No meals are available yet.'}</h2>
      {filtered ? (
        <button className="text-action" onClick={onClear}>
          Clear filters
        </button>
      ) : (
        <p>
          Know a good deal near campus? <a href="/contribute">Share a food tip</a>
        </p>
      )}
    </div>
  )
}

export function ValueRanking({ meals, onViewDetails }) {
  if (!meals.length) return null
  return (
    <section className="value-ranking">
      <h2>Best calories per dollar</h2>
      <ol>
        {meals.map((meal, i) => (
          <li key={meal.id}>
            <button onClick={() => onViewDetails(meal)} data-meal-detail={meal.id}>
              <span className="rank">{i + 1}</span>
              <span className="rank-name">
                {meal.name}
                <small>{meal.restaurant_name}</small>
              </span>
              <span className="rank-metric">
                {meal.calories_per_dollar} cal/$<small>{formatPrice(meal.price)}</small>
              </span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  )
}
