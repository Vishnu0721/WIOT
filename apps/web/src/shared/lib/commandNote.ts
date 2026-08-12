/** Display-only helper: keep the raw agent note, show a short reason first. */

export interface FriendlyCommandNote {
  summary: string
  detail?: string
}

export function friendlyCommandNote(
  raw: string | null | undefined,
): FriendlyCommandNote | null {
  const note = raw?.trim()
  if (!note) return null

  const lower = note.toLowerCase()

  if (
    lower.includes('winerror 10061') ||
    lower.includes('actively refused') ||
    lower.includes('econnrefused') ||
    lower.includes('connection refused')
  ) {
    return {
      summary:
        'Could not reach the agent. Start the OS agent webhook, then try again.',
      detail: note,
    }
  }

  if (lower.includes('timed out') || lower.includes('timeout')) {
    return {
      summary:
        'The agent did not respond in time. Check that it is online and reachable.',
      detail: note,
    }
  }

  if (lower.includes('no agent webhook url')) {
    return {
      summary: 'This device has no registered agent webhook yet.',
      detail: note,
    }
  }

  if (note.length > 160) {
    return {
      summary: `${note.slice(0, 140).trimEnd()}…`,
      detail: note,
    }
  }

  return { summary: note }
}
