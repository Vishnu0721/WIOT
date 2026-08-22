import { Link } from 'react-router-dom'

/** Same header action used on webhook and other inner pages. */
export function BackToDevices() {
  return (
    <Link className="btn btn--secondary" to="/devices">
      Back to devices
    </Link>
  )
}
