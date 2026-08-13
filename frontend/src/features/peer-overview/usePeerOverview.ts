import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { apiClient, type PeerOverviewApi } from '../../api/client'
import type {
  Company,
  CompanyComparison,
  CompanySummary,
  Publication,
} from '../../api/contracts'

type LoadState = 'loading' | 'ready' | 'error'
type SummaryState = 'idle' | 'loading' | 'ready' | 'error'

interface BaseData {
  companies: Company[]
  comparison: CompanyComparison[]
  publication: Publication
  comparisonYear: number | null
}

export interface PeerOverviewState {
  state: LoadState
  summaryState: SummaryState
  data: BaseData | null
  summary: CompanySummary | null
  selectedTicker: string | null
  error: string | null
  summaryError: string | null
  selectTicker: (ticker: string) => void
  retry: () => void
  retrySummary: () => void
}

const EMPTY_DATA: BaseData = {
  companies: [],
  comparison: [],
  publication: {
    run_id: '',
    build_hash: '',
    business_checksum: '',
    published_at: '',
  },
  comparisonYear: null,
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : 'The analytics request failed.'
}

export function usePeerOverview(api: PeerOverviewApi = apiClient): PeerOverviewState {
  const [searchParams, setSearchParams] = useSearchParams()
  const [state, setState] = useState<LoadState>('loading')
  const [summaryState, setSummaryState] = useState<SummaryState>('idle')
  const [data, setData] = useState<BaseData | null>(null)
  const [summary, setSummary] = useState<CompanySummary | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [summaryError, setSummaryError] = useState<string | null>(null)
  const [baseVersion, setBaseVersion] = useState(0)
  const [summaryVersion, setSummaryVersion] = useState(0)
  const summaryRequest = useRef(0)

  useEffect(() => {
    const controller = new AbortController()
    setState('loading')
    setError(null)
    Promise.all([
      api.companies(controller.signal),
      api.comparison(controller.signal),
      api.health(controller.signal),
    ])
      .then(([companies, comparison, health]) => {
        const comparisonYear =
          typeof comparison.meta.filters?.fiscal_year === 'number'
            ? comparison.meta.filters.fiscal_year
            : comparison.data[0]?.fiscal_year ?? null
        setData({
          companies: companies.data,
          comparison: comparison.data,
          publication: health.data.publication,
          comparisonYear,
        })
        setState('ready')
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === 'AbortError') return
        setData(EMPTY_DATA)
        setError(message(reason))
        setState('error')
      })
    return () => controller.abort()
  }, [api, baseVersion])

  const selectedTicker = useMemo(() => {
    if (!data?.companies.length) return null
    const requested = searchParams.get('ticker')?.toUpperCase()
    return data.companies.some((company) => company.ticker === requested)
      ? requested ?? data.companies[0].ticker
      : data.companies[0].ticker
  }, [data, searchParams])

  useEffect(() => {
    if (!selectedTicker) return
    if (searchParams.get('ticker')?.toUpperCase() === selectedTicker) return
    setSearchParams({ ticker: selectedTicker }, { replace: true })
  }, [searchParams, selectedTicker, setSearchParams])

  useEffect(() => {
    if (!selectedTicker) {
      setSummaryState('idle')
      setSummary(null)
      return
    }
    const controller = new AbortController()
    const requestId = summaryRequest.current + 1
    summaryRequest.current = requestId
    setSummaryState('loading')
    setSummaryError(null)
    api
      .summary(selectedTicker, controller.signal)
      .then((response) => {
        if (summaryRequest.current !== requestId) return
        setSummary(response.data)
        setSummaryState('ready')
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === 'AbortError') return
        if (summaryRequest.current !== requestId) return
        setSummary(null)
        setSummaryError(message(reason))
        setSummaryState('error')
      })
    return () => controller.abort()
  }, [api, selectedTicker, summaryVersion])

  const selectTicker = useCallback(
    (ticker: string) => setSearchParams({ ticker: ticker.toUpperCase() }),
    [setSearchParams],
  )
  const retry = useCallback(() => setBaseVersion((version) => version + 1), [])
  const retrySummary = useCallback(
    () => setSummaryVersion((version) => version + 1),
    [],
  )

  return {
    state,
    summaryState,
    data,
    summary,
    selectedTicker,
    error,
    summaryError,
    selectTicker,
    retry,
    retrySummary,
  }
}
