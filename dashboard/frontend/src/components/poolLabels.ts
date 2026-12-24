/** Words for the values of test cases. */
import { CaseType, Priority } from '../services/api'

export const CASE_TYPES: Record<CaseType, string> = {
  test_cases: 'Usual',
  edge_cases: 'Edge case',
  negative_cases: 'Negative case',
}

export const PRIORITIES: Priority[] = ['high', 'normal', 'low']
