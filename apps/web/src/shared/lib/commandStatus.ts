/** Map portal_commands / teammate status → UI labels. */
export function commandStatusLabel(status: string): string {
  switch (status) {
    case 'queued':
    case 'pending':
      return 'Pending'
    case 'sent':
    case 'dispatched':
      return 'Dispatched'
    case 'acked':
    case 'completed':
      return 'Completed ✓'
    case 'failed':
      return 'Failed'
    default:
      return status
  }
}

export function isCommandInFlight(status: string): boolean {
  return (
    status === 'queued' ||
    status === 'sent' ||
    status === 'pending' ||
    status === 'dispatched'
  )
}
