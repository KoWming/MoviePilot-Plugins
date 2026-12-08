import { computed, getCurrentInstance, inject, reactive } from 'vue'

export const DEFAULT_PLUGIN_ID = 'LocalPluginRepo'

function createFallbackFetchClient() {
  const buildUrl = (url, params) => {
    const clean = String(url || '').replace(/^\/+/, '')
    const base = `/api/v1/${clean}`
    if (!params || typeof params !== 'object') return base
    const usp = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') {
        usp.append(k, String(v))
      }
    })
    const qs = usp.toString()
    return qs ? `${base}?${qs}` : base
  }

  return {
    async get(url, options = {}) {
      const target = buildUrl(url, options.params)
      const res = await fetch(target, { credentials: 'include' })
      if (options.responseType === 'blob') {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        return res.blob()
      }
      return res.json()
    },
    async post(url, data, options = {}) {
      const target = buildUrl(url, options.params)
      const isForm = typeof FormData !== 'undefined' && data instanceof FormData
      const res = await fetch(target, {
        method: 'POST',
        credentials: 'include',
        headers: isForm ? undefined : { 'Content-Type': 'application/json' },
        body: isForm ? data : JSON.stringify(data ?? {}),
      })
      return res.json()
    },
    async put(url, data, options = {}) {
      const target = buildUrl(url, options.params)
      const res = await fetch(target, {
        method: 'PUT',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data ?? {}),
      })
      return res.json()
    },
  }
}

export function formatBytes(bytes) {
  const val = Number(bytes || 0)
  if (!Number.isFinite(val) || val <= 0) return '0 B'
  if (val < 1024) return `${val} B`
  if (val < 1024 * 1024) return `${(val / 1024).toFixed(1)} KB`
  return `${(val / (1024 * 1024)).toFixed(2)} MB`
}

export function shortRepoName(repoPath) {
  const raw = String(repoPath || '').trim()
  if (!raw) return '默认仓库'
  const parts = raw.replace(/\\/g, '/').replace(/\/+$/, '').split('/')
  return parts[parts.length - 1] || raw
}

export function useHostBridge(props) {
  const injectedSdk = inject('moviepilot:sdk', null)
  const injectedToast = inject('moviepilot:toast', null)
  const globalToast =
    getCurrentInstance()?.appContext?.config?.globalProperties?.$toast || null

  const fallbackSnackbar = reactive({
    show: false,
    color: 'info',
    text: '',
  })

  const sdk = computed(() => {
    const candidate = props?.hostSdk ?? injectedSdk
    if (candidate && (candidate.version === 1 || typeof candidate.supports === 'function')) {
      return candidate
    }
    return null
  })

  const resolvedPluginId = computed(() => {
    return (
      props?.pluginId ||
      sdk.value?.context?.pluginId ||
      DEFAULT_PLUGIN_ID
    )
  })

  const apiClient = computed(() => {
    return (
      sdk.value?.api ||
      props?.api ||
      (typeof window !== 'undefined' && window.MoviePilotAPI) ||
      createFallbackFetchClient()
    )
  })

  const canSelectServerDirectory = computed(() => {
    return Boolean(sdk.value?.supports?.('files.select') && sdk.value?.files?.select)
  })

  function pluginEndpoint(subPath) {
    const clean = String(subPath || '').replace(/^\/+/, '')
    return `plugin/${resolvedPluginId.value}/${clean}`
  }

  function notify(type, text) {
    if (!text) return
    const uiToast = sdk.value?.ui?.toast || injectedToast || globalToast
    const method =
      type === 'error'
        ? 'error'
        : type === 'warning'
        ? 'warning'
        : type === 'success'
        ? 'success'
        : 'info'
    if (uiToast) {
      if (typeof uiToast[method] === 'function') {
        uiToast[method](text)
        return
      }
      if (method === 'warning' && typeof uiToast.warn === 'function') {
        uiToast.warn(text)
        return
      }
      if (typeof uiToast === 'function') {
        uiToast(text)
        return
      }
    }
    fallbackSnackbar.color = method
    fallbackSnackbar.text = text
    fallbackSnackbar.show = true
  }

  async function selectServerDirectory(initialPath = '') {
    if (!canSelectServerDirectory.value) return null
    try {
      const result = await sdk.value.files.select({
        instances: false,
        storage: 'local',
        kind: 'directory',
        multiple: false,
        initial: initialPath || undefined,
      })
      if (result?.success && result.data) {
        const picked = Array.isArray(result.data) ? result.data[0] : result.data
        return picked?.path || null
      }
    } catch {
      // 用户取消或权限受限时静默回退至手工输入
    }
    return null
  }

  async function downloadZipFile(subPath, fallbackFilename, params = undefined) {
    const endpoint = pluginEndpoint(subPath)
    const blobData = await apiClient.value.get(endpoint, {
      params,
      responseType: 'blob',
      feedback: 'silent',
    })
    const blob =
      blobData instanceof Blob
        ? blobData
        : new Blob([blobData], { type: 'application/zip' })
    const objectUrl = URL.createObjectURL(blob)
    try {
      const anchor = document.createElement('a')
      anchor.href = objectUrl
      anchor.download = fallbackFilename || 'plugin_export.zip'
      anchor.style.display = 'none'
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
    } finally {
      setTimeout(() => URL.revokeObjectURL(objectUrl), 1500)
    }
  }

  return {
    sdk,
    apiClient,
    resolvedPluginId,
    canSelectServerDirectory,
    fallbackSnackbar,
    pluginEndpoint,
    notify,
    selectServerDirectory,
    downloadZipFile,
  }
}
