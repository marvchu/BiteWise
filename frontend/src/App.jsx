import { FoodShortcuts } from './components/Browse.jsx'
import { Announcements } from './components/Catalog.jsx'
import { useState } from 'react'
import './App.css'
import { useHomepage } from './hooks/useHomepage.js'
import { useLocation } from './hooks/useLocation.js'
import { useRestaurantSearch } from './hooks/useRestaurantSearch.js'
import { MealDetailsDialog } from './components/MealDetailsDialog.jsx'

import { Header, SearchBar, FilterChips } from './components/Finder.jsx'
import {
  RestaurantResults,
  ValueRanking,
  Discovery,
  Skeleton,
  EmptyMeals,
} from './components/Meals.jsx'

function App() {
  const [page, setPage] = useState('Discover')
  const browsing = page === 'Discover' || page === 'Restaurants'
  const [selectedMeal, setSelectedMeal] = useState(null)
  const [isDarkMode, setIsDarkMode] = useState(
    () => localStorage.getItem('bitewise-theme') === 'dark',
  )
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
  } = useHomepage(budget, location.coordinates, sort, params, page)

  const ranked = (homepageData?.best_calories_per_dollar ?? []).filter(
    (m) => !budget || m.price <= Number(budget),
  )
  function navigate(destination) {
    setPage(destination)
    setQuery('')
    setSubmittedSearch(destination === 'Restaurants' ? { query: '' } : null)
  }

  function search(term) {
    setPage('Restaurants')
    setQuery(term)
    setSubmittedSearch({ query: term })
  }

  function handleSearch(event) {
    event.preventDefault()
    search(query.trim())
  }

  return (
    <div className="app-theme" data-theme={isDarkMode ? 'dark' : 'light'}>
      <main className="app-shell">
        <Header
          page={page}
          navigate={navigate}
          isDarkMode={isDarkMode}
          onToggleTheme={() => {
            setIsDarkMode(!isDarkMode)
            localStorage.setItem('bitewise-theme', isDarkMode ? 'light' : 'dark')
          }}
          location={location}
        />
        {location.error && <p role="status">{location.error}</p>}
        <section className="hero-panel">
          {browsing ? (
            <>
              <SearchBar
                budget={budget}
                query={query}
                isSearching={isSearching}
                onBudgetChange={setBudget}
                onQueryChange={setQuery}
                onSubmit={handleSearch}
              />
              <FoodShortcuts search={search} selected={submittedSearch?.query} />
              <FilterChips
                sort={sort}
                onSortChange={setSelectedSort}
                location={location}
                filters={filters}
                setFilters={setFilters}
              />
            </>
          ) : (
            <div className={'feed-heading ' + (page === 'Deals' ? 'promos' : 'events')}>
              <p>Berkeley, CA</p>
              <h1>{page === 'Deals' ? 'Deals & specials' : 'Free food today'}</h1>
            </div>
          )}
          {((!submittedSearch && isHomepageLoading) || (submittedSearch && isSearching)) && (
            <Skeleton />
          )}
          {!submittedSearch && homepageError ? (
            <div className="empty-state" role="alert">
              <p>{homepageError}</p>
              <button type="button" onClick={retryHomepage}>
                Try again
              </button>
            </div>
          ) : null}
          {page === 'Discover' && !isHomepageLoading && !homepageError && homepageData?.featured ? (
            <>
              <Discovery
                data={homepageData}
                budget={budget}
                sort={sort}
                onViewDetails={setSelectedMeal}
              />
              <button className="browse-all" onClick={() => navigate('Restaurants')}>
                Browse all restaurants →
              </button>
              <ValueRanking meals={ranked} onViewDetails={setSelectedMeal} />
            </>
          ) : null}
          {page === 'Discover' &&
          !isHomepageLoading &&
          !homepageError &&
          !homepageData?.featured ? (
            <EmptyMeals filtered={Boolean(params)} onClear={() => setFilters({})} />
          ) : null}
        </section>
        {submittedSearch && (
          <>
            <button className="text-action" onClick={() => navigate('Discover')}>
              ← Back to all food
            </button>
            <RestaurantResults
              query={submittedSearch?.query || ''}
              results={searchResults}
              deals={homepageError || isHomepageLoading ? [] : (homepageData?.active_deals ?? [])}
              error={searchError}
              retry={() => search(submittedSearch.query)}
              reset={() => {
                setBudget('')
                setFilters({})
                search('')
              }}
              hasSearched={hasSearched && !isSearching}
              onViewDetails={setSelectedMeal}
            />
          </>
        )}
        {!isHomepageLoading && homepageData && !homepageError && page === 'Deals' && (
          <Announcements
            title="Active specials"
            records={homepageData.active_deals}
            empty="No active deals right now"
          />
        )}
        {!isHomepageLoading && homepageData && !homepageError && page === 'Free food' && (
          <Announcements
            title="Campus events"
            records={homepageData.free_food_today}
            empty="No verified events today"
          />
        )}
        {page === 'Discover' && !isHomepageLoading && homepageData && !homepageError ? (
          <>
            <Announcements
              title="Student discounts"
              records={homepageData.active_deals.filter((r) => r.deal_type === 'student_discount')}
            />
            <Announcements
              title="Active specials"
              records={homepageData.active_deals.filter((r) => r.deal_type !== 'student_discount')}
            />
            <Announcements title="Free food today" records={homepageData.free_food_today} />
          </>
        ) : null}
        <footer className="contribution-links">
          <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>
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
