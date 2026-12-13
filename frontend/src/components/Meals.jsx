import { Rail } from './Browse.jsx'
import { ArrowUpRight, Sparkles, Utensils } from 'lucide-react'
import { Distance } from './Distance.jsx'
function formatPrice(price) {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
  }).format(price)
}

export function RestaurantResults({ query, results, error, hasSearched, onViewDetails }) {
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
          {error}
        </div>
      ) : null}
      {!error && results.length === 0 ? (
        <div className="empty-state">No restaurants have a matching meal within this budget.</div>
      ) : null}
      {!error && results.length > 0 ? (
        <div className="restaurant-results-grid">
          {results.map((restaurant) => (
            <article
              className="restaurant-result"
              key={restaurant.id + '-' + restaurant.matching_items[0].location?.id}
            >
              <div>
                <h3>{restaurant.name}</h3>
                {restaurant.address ? <p>{restaurant.address}</p> : null}
                <Distance miles={restaurant.distance_miles} />
              </div>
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
      {meal.restrictions && <p>{meal.restrictions}</p>}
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

export function FeaturedMeal({ meal, budget, sort, onViewDetails }) {
  const over = budget && meal.price > Number(budget)
  const reason = over
    ? 'Lowest price above budget'
    : sort === 'distance_miles'
      ? 'Closest'
      : sort === 'recommended'
        ? 'Recommended'
        : meal.verification_status === 'listed'
          ? 'Lowest listed price'
          : 'Best price'
  return (
    <section className="featured" aria-labelledby="featured-title">
      <div>
        <span className="badge">
          <Sparkles />
          {reason}
        </span>
        <h2 id="featured-title">{meal.name}</h2>
        <MealInfo meal={meal} />
        <Nutrition meal={meal} />
      </div>
      <div className="featured-action">
        <Price meal={meal} />
        <Details meal={meal} onViewDetails={onViewDetails} />
      </div>
    </section>
  )
}

export function MealSection({ title, meals, reason, onViewDetails }) {
  if (!meals.length) return null
  return (
    <Rail title={title}>
      {meals.map((meal) => (
        <article className="meal-card" key={meal.id}>
          <div className="meal-top">
            <h3>{meal.name}</h3>
            <Price meal={meal} />
          </div>
          <MealInfo meal={meal} />
          <Nutrition meal={meal} />
          <div className="meal-bottom">
            <span>{reason}</span>
            <Details meal={meal} onViewDetails={onViewDetails} />
          </div>
        </article>
      ))}
    </Rail>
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
