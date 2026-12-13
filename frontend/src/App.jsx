import { Announcements } from './components/Catalog.jsx'
import { useState } from 'react'
import './App.css'
import { useHomepage } from './hooks/useHomepage.js'
import { useLocation } from './hooks/useLocation.js'
import { useRestaurantSearch } from './hooks/useRestaurantSearch.js'
import { MealDetailsDialog } from './components/MealDetailsDialog.jsx'

import { Header, SearchBar, FilterChips } from './components/Finder.jsx'
import { RestaurantResults, FeaturedMeal, MealSection, EmptyMeals } from './components/Meals.jsx'

function App() {
  const [selectedMeal, setSelectedMeal] = useState(null)
  const [isDarkMode, setIsDarkMode] = useState(false)
  const [query, setQuery] = useState('')
  const [budget, setBudget] = useState('')
  const location = useLocation()
  const [selectedSort, setSelectedSort] = useState('price')
  const sort = !location.coordinates && selectedSort === 'distance_miles' ? 'price' : selectedSort
  const [filters, setFilters] = useState({})
  const params = new URLSearchParams(
    Object.entries(filters).filter(([k, v]) => v && (k !== 'max_miles' || location.coordinates)),
  ).toString()
  const [submittedSearch, setSubmittedSearch] = useState(null)
  const {
    results: searchResults,
    error: searchError,
    isSearching,
    hasSearched,
  } = useRestaurantSearch(submittedSearch, budget, location.coordinates, sort, params)
  const {
    data: homepageData,
    error: homepageError,
    isLoading: isHomepageLoading,
    retry: retryHomepage,
  } = useHomepage(budget, location.coordinates, sort, params)

  function handleSearch(event) {
    event.preventDefault()
    setSubmittedSearch({ query: query.trim() })
  }

  return (
    <div className="app-theme" data-theme={isDarkMode ? 'dark' : 'light'}>
      <main className="app-shell">
        <Header
          isDarkMode={isDarkMode}
          onToggleTheme={() => setIsDarkMode((current) => !current)}
          location={location}
        />
        <section className="hero-panel">
          <SearchBar
            budget={budget}
            query={query}
            isSearching={isSearching}
            onBudgetChange={setBudget}
            onQueryChange={setQuery}
            onSubmit={handleSearch}
          />
          <FilterChips
            sort={sort}
            onSortChange={setSelectedSort}
            location={location}
            filters={filters}
            setFilters={setFilters}
          />
          {!submittedSearch && isHomepageLoading ? (
            <div className="empty-state" role="status">
              Loading recommendations...
            </div>
          ) : null}
          {!submittedSearch && homepageError ? (
            <div className="empty-state" role="alert">
              <p>{homepageError}</p>
              <button type="button" onClick={retryHomepage}>
                Try again
              </button>
            </div>
          ) : null}
          {!submittedSearch && !isHomepageLoading && !homepageError && homepageData?.featured ? (
            <FeaturedMeal
              meal={homepageData.featured}
              budget={budget}
              sort={sort}
              onViewDetails={setSelectedMeal}
            />
          ) : null}
          {!submittedSearch && !isHomepageLoading && !homepageError && !homepageData?.featured ? (
            <EmptyMeals filtered={Boolean(params)} onClear={() => setFilters({})} />
          ) : null}
        </section>
        {submittedSearch && (
          <>
            <button
              className="text-action"
              onClick={() => {
                setSubmittedSearch(null)
                setQuery('')
              }}
            >
              ← Back to all food
            </button>
            <RestaurantResults
              query={submittedSearch?.query || ''}
              results={searchResults}
              error={searchError}
              hasSearched={hasSearched && !isSearching}
              onViewDetails={setSelectedMeal}
            />
          </>
        )}
        {!submittedSearch && homepageData && !homepageError ? (
          <>
            <MealSection
              title={budget ? `More up to ${budget}` : 'More nearby'}
              meals={homepageData.meals_under_budget.filter(
                (m) => m.id !== homepageData.featured?.id,
              )}
              reason={budget ? `Up to ${budget}` : 'Nearby'}
              onViewDetails={setSelectedMeal}
            />
            <Announcements title="Active specials" records={homepageData.active_deals} />
            <Announcements title="Free food today" records={homepageData.free_food_today} />
            <MealSection
              title="Best calories per dollar"
              meals={homepageData.best_calories_per_dollar}
              reason={null}
              onViewDetails={setSelectedMeal}
            />
          </>
        ) : null}
        <footer className="contribution-links">
          <a href="/contribute">Share a food tip</a> · <a href="/restaurant">Restaurant updates</a>
        </footer>
      </main>
      {selectedMeal ? (
        <MealDetailsDialog
          meal={selectedMeal}
          location={location}
          onClose={() => setSelectedMeal(null)}
        />
      ) : null}
    </div>
  )
}

export default App
