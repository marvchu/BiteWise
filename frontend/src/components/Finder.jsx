import { Navigation } from './Browse.jsx'
import {
  MapPin,
  Moon,
  Sun,
  Search,
  SlidersHorizontal,
  ArrowDownUp,
  CircleDollarSign,
} from 'lucide-react'
import { LocationSelector } from './LocationSelector.jsx'
import { CatalogFilters } from './Catalog.jsx'
import { useState } from 'react'

export function Header({ isDarkMode, onToggleTheme, location, page, navigate }) {
  return (
    <header className="app-header">
      <a className="brand" href="/">
        <img src="/bite.svg" width="40" height="40" alt="" />
        BiteWise
      </a>
      <Navigation page={page} navigate={navigate} />
      <div className="header-actions">
        <LocationSelector location={location} />
        <button
          aria-label={isDarkMode ? 'Use light theme' : 'Use dark theme'}
          onClick={onToggleTheme}
        >
          {isDarkMode ? <Sun /> : <Moon />}
        </button>
      </div>
    </header>
  )
}

export function SearchBar({ budget, query, isSearching, onBudgetChange, onQueryChange, onSubmit }) {
  return (
    <form className="search" role="search" onSubmit={onSubmit}>
      <img className="bowl" src="/bowl.svg" alt="" />
      <div className="search-heading">
        <p>
          <MapPin size={17} /> Berkeley, CA
        </p>
        <h1>
          Find your next <em>bite.</em>
        </h1>
      </div>
      <div className="search-row">
        <label className="search-field">
          <Search />
          <input
            type="search"
            aria-label="Search food or restaurants"
            placeholder="Search food or restaurants"
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
          />
        </label>
        <label className="budget-control">
          <CircleDollarSign />
          <select
            aria-label="Budget"
            value={budget}
            onChange={(e) => onBudgetChange(e.target.value)}
          >
            <option value="">Any price</option>
            {[5, 10, 15, 20].map((amount) => (
              <option value={amount} key={amount}>
                Up to ${amount}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={isSearching}>
          {isSearching ? 'Searching…' : 'Search'}
        </button>
      </div>
    </form>
  )
}

export function FilterChips({ sort, onSortChange, location, filters, setFilters }) {
  const [expanded, setExpanded] = useState(false)
  const more = Object.entries(filters).filter(
    ([key, v]) => !['kind', 'max_miles'].includes(key) && v,
  ).length
  return (
    <div className="filter-area">
      <div className="filter-strip">
        <label className="chip">
          <ArrowDownUp />
          <select
            aria-label="Sort meals"
            value={sort}
            onChange={(e) => onSortChange(e.target.value)}
          >
            <option value="price">Lowest price</option>
            <option value="recommended">Recommended</option>
            <option value="distance_miles" disabled={!location.coordinates}>
              Closest
            </option>
          </select>
        </label>
        {location.coordinates ? (
          <select
            className="chip"
            aria-label="Distance"
            value={filters.max_miles || ''}
            onChange={(e) => setFilters({ ...filters, max_miles: e.target.value })}
          >
            <option value="">Any distance</option>
            <option value="0.5">Within ½ mile</option>
            <option value="1">Within a mile</option>
            <option value="2">Within 2 miles</option>
          </select>
        ) : (
          <button
            className="chip"
            disabled={location.isLocating}
            onClick={() => {
              onSortChange('distance_miles')
              location.requestLocation()
            }}
          >
            <MapPin />
            Nearby
          </button>
        )}
        <CatalogFilters filters={filters} setFilters={setFilters} primary />
        <button
          className={'chip' + (more || expanded ? ' active' : '')}
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          <SlidersHorizontal />
          Filters{more ? ' (' + more + ')' : ''}
        </button>
        {Object.values(filters).some(Boolean) && (
          <button className="text-action" onClick={() => setFilters({})}>
            Clear filters
          </button>
        )}
      </div>
      {expanded && <CatalogFilters filters={filters} setFilters={setFilters} />}
    </div>
  )
}
