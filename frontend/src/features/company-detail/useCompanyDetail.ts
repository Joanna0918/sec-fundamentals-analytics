import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import {
  apiClient,
  type CompanyDetailApi,
} from '../../api/client'
import type {
  Company,
  Filing,
  MetricMetadata,
  MetricObservation,
  Publication,
} from '../../api/contracts'
import { latestPeriods } from '../../lib/presentation'

type LoadState = 'idle' | 'loading' | 'ready' | 'error'

interface BaseData {
  companies: Company[]
  metadata: MetricMetadata[]
  publication: Publication
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : 'The analytics request failed.'
}

export function useCompanyDetail(
  routeTicker: string | undefined,
  api: CompanyDetailApi = apiClient,
) {
  const ticker = routeTicker?.toUpperCase() ?? ''
  const [baseState, setBaseState] = useState<LoadState>('loading')
  const [baseData, setBaseData] = useState<BaseData | null>(null)
  const [baseError, setBaseError] = useState<string | null>(null)
  const [coreState, setCoreState] = useState<LoadState>('idle')
  const [annual, setAnnual] = useState<MetricObservation[]>([])
  const [quarterly, setQuarterly] = useState<MetricObservation[]>([])
  const [coreError, setCoreError] = useState<string | null>(null)
  const [filingState, setFilingState] = useState<LoadState>('idle')
  const [filings, setFilings] = useState<Filing[]>([])
  const [filingError, setFilingError] = useState<string | null>(null)
  const [baseVersion, setBaseVersion] = useState(0)
  const [coreVersion, setCoreVersion] = useState(0)
  const [filingVersion, setFilingVersion] = useState(0)
  const coreRequest = useRef(0)
  const filingRequest = useRef(0)

  useEffect(() => {
    const controller = new AbortController()
    setBaseState('loading')
    setBaseError(null)
    Promise.all([
      api.companies(controller.signal),
      api.metricMetadata(controller.signal),
      api.health(controller.signal),
    ])
      .then(([companies, metadata, health]) => {
        setBaseData({
          companies: companies.data,
          metadata: metadata.data,
          publication: health.data.publication,
        })
        setBaseState('ready')
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === 'AbortError') return
        setBaseError(message(reason))
        setBaseState('error')
      })
    return () => controller.abort()
  }, [api, baseVersion])

  const company = useMemo(
    () => baseData?.companies.find((item) => item.ticker === ticker) ?? null,
    [baseData, ticker],
  )
  const invalidTicker = baseState === 'ready' && company === null

  useEffect(() => {
    if (!company) {
      setCoreState('idle')
      setAnnual([])
      setQuarterly([])
      return
    }
    const controller = new AbortController()
    const requestId = coreRequest.current + 1
    coreRequest.current = requestId
    setCoreState('loading')
    setCoreError(null)
    Promise.all([
      api.metrics(company.ticker, 'annual', controller.signal),
      api.metrics(company.ticker, 'quarterly', controller.signal),
    ])
      .then(([annualResponse, quarterlyResponse]) => {
        if (coreRequest.current !== requestId) return
        setAnnual(annualResponse.data)
        setQuarterly(quarterlyResponse.data)
        setCoreState('ready')
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === 'AbortError') return
        if (coreRequest.current !== requestId) return
        setCoreError(message(reason))
        setCoreState('error')
      })
    return () => controller.abort()
  }, [api, company, coreVersion])

  useEffect(() => {
    if (!company) {
      setFilingState('idle')
      setFilings([])
      return
    }
    const controller = new AbortController()
    const requestId = filingRequest.current + 1
    filingRequest.current = requestId
    setFilingState('loading')
    setFilingError(null)
    api
      .filings(company.ticker, controller.signal)
      .then((response) => {
        if (filingRequest.current !== requestId) return
        setFilings(response.data)
        setFilingState('ready')
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === 'AbortError') return
        if (filingRequest.current !== requestId) return
        setFilingError(message(reason))
        setFilingState('error')
      })
    return () => controller.abort()
  }, [api, company, filingVersion])

  const annualPeriods = useMemo(() => latestPeriods(annual, 5), [annual])
  const quarterlyPeriods = useMemo(() => latestPeriods(quarterly, 12), [quarterly])

  return {
    ticker,
    baseState,
    baseData,
    baseError,
    company,
    invalidTicker,
    coreState,
    annual,
    quarterly,
    annualPeriods,
    quarterlyPeriods,
    coreError,
    filingState,
    filings,
    filingError,
    retryBase: useCallback(() => setBaseVersion((version) => version + 1), []),
    retryCore: useCallback(() => setCoreVersion((version) => version + 1), []),
    retryFilings: useCallback(() => setFilingVersion((version) => version + 1), []),
  }
}
