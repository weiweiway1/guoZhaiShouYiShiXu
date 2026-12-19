import { defineStore } from 'pinia'
import api from '../api'

/** 全局共享状态：期限字典 + 模型清单（配置驱动，FR 非功能"可扩展"）。 */
export const useAppStore = defineStore('app', {
  state: () => ({
    maturities: [],   // [{maturity_code, maturity_months, label}]
    models: [],       // [{model_id, model_type, status, metrics_summary, ...}]
    dataMeta: null,   // {min_date, max_date, rows_total}
    overview: null,
    loaded: false,
  }),
  getters: {
    activeModels: (s) => s.models.filter((m) => m.status === 'ACTIVE'),
    maturityLabels: (s) => Object.fromEntries(s.maturities.map((m) => [m.maturity_code, m.label])),
  },
  actions: {
    async load(force = false) {
      if (this.loaded && !force) return
      const [mats, models, snap] = await Promise.all([
        api.maturities(),
        api.models(),
        api.snapshot(),
      ])
      this.maturities = mats.data || []
      this.models = models.data || []
      this.overview = snap.data || {}
      this.dataMeta = snap.data?.meta || null
      this.loaded = true
    },
  },
})
