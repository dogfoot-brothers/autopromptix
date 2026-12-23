import { formatRelativeTime, formatTime, parseTimestamp } from '../format'

/** "2 hours ago", with the exact time for the pointer and for programs. */
const Time: React.FC<{ value: string }> = ({ value }) => (
  <time
    dateTime={parseTimestamp(value).toISOString()}
    title={formatTime(value)}
    style={{ whiteSpace: 'nowrap' }}
  >
    {formatRelativeTime(value)}
  </time>
)

export default Time
