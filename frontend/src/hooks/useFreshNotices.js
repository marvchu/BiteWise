import { useEffect, useState } from 'react'

export function useFreshNotices(records) {
  const [time, setTime] = useState(Date.now)
  useEffect(() => {
    if (!records.length) return
    const timer = setInterval(() => setTime(Date.now()), 15000)
    return () => clearInterval(timer)
  }, [records.length])
  return records.filter(
    (r) => Date.parse(r.ends_at) > time && Date.parse(r.last_checked) + 7 * 86400000 > time,
  )
}
