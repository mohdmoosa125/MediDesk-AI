import { useLocation } from 'react-router'

/** Test helper: prints the current router location so tests can assert navigation. */
export function LocationProbe() {
  const location = useLocation()
  return <p data-testid="location">{location.pathname + location.search}</p>
}
