import { useEffect, useState } from 'react'

export function useHomepage(budget, coordinates, sort = 'price', filters = '', page = 'Discover') {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [requestVersion, setRequestVersion] = useState(0)

  useEffect(() => {
    if (page === 'Restaurants') return
    const controller = new AbortController()

    async function loadHomepage() {
      setIsLoading(true)
      setError('')

      const params = new URLSearchParams(filters)
      if (budget) params.set('max_price', budget)
      params.set('sort', sort)
      if (coordinates) {
        params.set('latitude', coordinates.latitude)
        params.set('longitude', coordinates.longitude)
      }

      try {
        const response = await fetch(`/api/homepage?${params.toString()}`, {
          signal: controller.signal,
        })
        if (!response.ok) throw new Error('Homepage request failed')
        const home = await response.json()
        if (!controller.signal.aborted) setData(home)
        // The homepage has a five-item limit. Keep it usable if the larger feed fails.
        if (page === 'Discover' && home.featured && !controller.signal.aborted) {
          setIsLoading(false)
          const feed = await fetch('/api/menu-items?' + params, { signal: controller.signal })
            .then((response) => (response.ok ? response.json() : null))
            .catch(() => null)
          if (!controller.signal.aborted && Array.isArray(feed)) setData({ ...home, feed })
        }
      } catch (requestError) {
        if (requestError.name !== 'AbortError') {
          setData(null)
          setError('We couldn’t load food near Berkeley. Check your connection and try again.')
        }
      } finally {
        if (!controller.signal.aborted) setIsLoading(false)
      }
    }

    loadHomepage()
    return () => controller.abort()
  }, [budget, coordinates, sort, filters, page, requestVersion])

  return {
    data,
    error,
    isLoading,
    retry: () => setRequestVersion((current) => current + 1),
  }
}
