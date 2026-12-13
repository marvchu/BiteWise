import { MapPin, LocateFixed, X } from 'lucide-react'
export function LocationSelector({ location }) {
  return (
    <>
      <button
        className="location"
        onClick={location.requestLocation}
        disabled={location.isLocating}
      >
        {location.coordinates ? <LocateFixed /> : <MapPin />}
        {location.isLocating
          ? 'Locating…'
          : location.coordinates
            ? 'Update location'
            : 'Use my location'}
      </button>
      {location.coordinates && (
        <button aria-label="Clear location" onClick={location.clearLocation}>
          <X />
        </button>
      )}
    </>
  )
}
