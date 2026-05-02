import { defineStore } from 'pinia'
import api from '../api.js'

export const useIncidentStore = defineStore('incidents', {
  state: () => ({
    incidents: [],
    loading: false,
    error: null,
    lastUpdated: null,
  }),

  getters: {
    byId: (state) => (id) => state.incidents.find(i => i.id === id),
    activeCount: (state) => state.incidents.filter(i => ['OPEN', 'INVESTIGATING'].includes(i.status)).length,
    p0Count: (state) => state.incidents.filter(i => i.severity === 'P0').length,
  },

  actions: {
    async fetchIncidents() {
      this.loading = true
      this.error = null
      try {
        const { data } = await api.get('/incidents')
        this.incidents = data
        this.lastUpdated = new Date()
      } catch (e) {
        this.error = e.response?.data?.detail || 'Failed to load incidents'
      } finally {
        this.loading = false
      }
    },

    async updateStatus(id, status) {
      const { data } = await api.patch(`/incidents/${id}/status`, { status })
      const idx = this.incidents.findIndex(i => i.id === id)
      if (idx !== -1) this.incidents[idx] = data
      return data
    },

    upsertFromWS(incident) {
      const idx = this.incidents.findIndex(i => i.id === incident.id)
      if (idx !== -1) {
        this.incidents[idx] = incident
      } else {
        this.incidents.unshift(incident)
      }
    },
  },
})
