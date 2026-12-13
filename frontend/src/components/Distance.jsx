import { formatEstimatedWalkingDistance, formatEstimatedWalkingTime } from '../utils/distance.js'

export function Distance({ miles }) {
  const distance = formatEstimatedWalkingDistance(miles)
  if (distance === null) return null
  return (
    <span className="distance" title="Estimated route at a walking pace of 80 meters per minute">
      Est. {formatEstimatedWalkingTime(miles)} walk · {distance}
    </span>
  )
}
