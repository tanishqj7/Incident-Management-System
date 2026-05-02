<template>
  <div>
    <!-- Stats row -->
    <div class="stats-row">
      <div class="stat-card" v-for="s in statCards" :key="s.label">
        <div class="stat-val" :style="{ color: s.color }">{{ s.value }}</div>
        <div class="stat-label">{{ s.label }}</div>
      </div>
      <div class="stat-card refresh-card">
        <div class="stat-label">Auto-refresh</div>
        <div class="refresh-bar">
          <div class="refresh-fill" :style="{ width: refreshPct + '%' }"></div>
        </div>
        <div class="stat-label" style="margin-top:4px">{{ countdown }}s</div>
      </div>
    </div>

    <!-- Header -->
    <div class="page-header" style="margin-top:20px">
      <h1 class="page-title">Incident Feed</h1>
      <div style="display:flex;gap:8px;align-items:center">
        <!-- Severity filter -->
        <div class="filter-group">
          <button
            v-for="sev in ['ALL','P0','P1','P2']" :key="sev"
            class="filter-btn" :class="{ active: filter === sev }"
            @click="filter = sev"
          >{{ sev }}</button>
        </div>
        <button class="btn btn-sm" @click="reload" :disabled="store.loading">
          <span v-if="store.loading" class="spinner" style="width:12px;height:12px;border-width:1.5px"></span>
          <span v-else>↻</span>
          Refresh
        </button>
      </div>
    </div>

    <!-- Error -->
    <div v-if="store.error" class="error-box" style="margin-bottom:16px">{{ store.error }}</div>

    <!-- Loading -->
    <div v-if="store.loading && store.incidents.length === 0" class="loading">
      <span class="spinner"></span> Loading incidents…
    </div>

    <!-- Empty -->
    <div v-else-if="filtered.length === 0 && !store.loading" class="empty-state card" style="padding:60px">
      <div class="icon">🟢</div>
      <p>No incidents found. System nominal.</p>
    </div>

    <!-- Table -->
    <div v-else class="card">
      <table class="incident-table">
        <thead>
          <tr>
            <th>Severity</th>
            <th>Component</th>
            <th>Status</th>
            <th>Signals</th>
            <th>MTTR</th>
            <th>Created</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="inc in filtered" :key="inc.id"
            class="incident-row"
            :class="'row-' + inc.severity"
            @click="goDetail(inc.id)"
          >
            <td><span class="badge" :class="'badge-' + inc.severity">{{ inc.severity }}</span></td>
            <td class="mono comp-id" :title="inc.component_id">{{ inc.component_id }}</td>
            <td><span class="status" :class="'status-' + inc.status">{{ inc.status }}</span></td>
            <td class="mono center">{{ inc.signal_count }}</td>
            <td class="mono center">{{ formatMTTR(inc.mttr_seconds) }}</td>
            <td class="mono muted">{{ formatAge(inc.created_at) }}</td>
            <td @click.stop>
              <div style="display:flex;gap:6px">
                <button class="btn btn-sm" @click="goDetail(inc.id)">Detail</button>
                <button
                  v-if="inc.status !== 'CLOSED'"
                  class="btn btn-sm"
                  @click="nextStatus(inc)"
                  :disabled="transitioning === inc.id"
                >
                  {{ nextLabel(inc) }}
                </button>
                <router-link
                  v-if="inc.status === 'RESOLVED' && !inc.rca_id"
                  :to="`/incidents/${inc.id}/rca`"
                  class="btn btn-sm btn-primary"
                  @click.stop
                >+ RCA</router-link>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="store.lastUpdated" class="last-updated">
      Last updated: {{ store.lastUpdated.toLocaleTimeString() }}
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, inject } from 'vue'
import { useRouter } from 'vue-router'
import { useIncidentStore } from '../stores/incidents.js'

const store = useIncidentStore()
const router = useRouter()
const showToast = inject('showToast')
const filter = ref('ALL')
const transitioning = ref(null)
const REFRESH_INTERVAL = 10 // seconds
const countdown = ref(REFRESH_INTERVAL)
const refreshPct = ref(100)
let timer = null

const statCards = computed(() => [
  { label: 'Total', value: store.incidents.length, color: 'var(--text)' },
  { label: 'Active', value: store.activeCount, color: 'var(--open)' },
  { label: 'P0 Critical', value: store.p0Count, color: 'var(--p0)' },
  { label: 'P1 Warning', value: store.incidents.filter(i=>i.severity==='P1').length, color: 'var(--p1)' },
  { label: 'Resolved', value: store.incidents.filter(i=>i.status==='RESOLVED').length, color: 'var(--resolved)' },
])

const filtered = computed(() =>
  filter.value === 'ALL'
    ? store.incidents
    : store.incidents.filter(i => i.severity === filter.value)
)

const NEXT = { OPEN: 'INVESTIGATING', INVESTIGATING: 'RESOLVED', RESOLVED: 'CLOSED' }
const NEXT_LABEL = { OPEN: 'Investigate →', INVESTIGATING: 'Resolve →', RESOLVED: 'Close →' }

function nextLabel(inc) { return NEXT_LABEL[inc.status] || '' }

async function nextStatus(inc) {
  if (!NEXT[inc.status]) return
  if (inc.status === 'RESOLVED' && !inc.rca_id) {
    showToast('Submit RCA before closing this incident.', 'warning')
    return
  }
  transitioning.value = inc.id
  try {
    await store.updateStatus(inc.id, NEXT[inc.status])
    showToast(`Incident moved to ${NEXT[inc.status]}`, 'success')
  } catch (e) {
    showToast(e.message, 'error')
  } finally {
    transitioning.value = null
  }
}

function goDetail(id) { router.push(`/incidents/${id}`) }

function formatMTTR(s) {
  if (!s) return '—'
  if (s < 60) return `${Math.round(s)}s`
  if (s < 3600) return `${Math.round(s/60)}m`
  return `${(s/3600).toFixed(1)}h`
}

function formatAge(ts) {
  if (!ts) return '—'
  const diff = (Date.now() - new Date(ts)) / 1000
  if (diff < 60) return `${Math.round(diff)}s ago`
  if (diff < 3600) return `${Math.round(diff/60)}m ago`
  if (diff < 86400) return `${Math.round(diff/3600)}h ago`
  return new Date(ts).toLocaleDateString()
}

function reload() {
  store.fetchIncidents()
  countdown.value = REFRESH_INTERVAL
  refreshPct.value = 100
}

onMounted(() => {
  store.fetchIncidents()
  timer = setInterval(() => {
    countdown.value--
    refreshPct.value = (countdown.value / REFRESH_INTERVAL) * 100
    if (countdown.value <= 0) {
      store.fetchIncidents()
      countdown.value = REFRESH_INTERVAL
      refreshPct.value = 100
    }
  }, 1000)
})

onUnmounted(() => clearInterval(timer))
</script>

<style scoped>
.stats-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
  gap: 12px;
  margin-bottom: 4px;
}
.stat-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 14px 16px;
}
.stat-val { font-family: var(--font-mono); font-size: 26px; font-weight: 600; line-height: 1; margin-bottom: 4px; }
.stat-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-muted); }

.refresh-bar { height: 3px; background: var(--border); border-radius: 2px; margin-top: 6px; overflow: hidden; }
.refresh-fill { height: 100%; background: var(--accent); border-radius: 2px; transition: width 1s linear; }

.filter-group { display: flex; gap: 2px; background: var(--surface2); border: 1px solid var(--border); border-radius: var(--radius); padding: 2px; }
.filter-btn { padding: 3px 10px; border-radius: 5px; border: none; background: transparent; color: var(--text-muted); font-size: 12px; font-weight: 600; font-family: var(--font-mono); cursor: pointer; transition: all 0.15s; }
.filter-btn.active { background: var(--accent); color: #fff; }
.filter-btn:hover:not(.active) { color: var(--text); }

.incident-table { width: 100%; border-collapse: collapse; }
.incident-table thead tr { border-bottom: 1px solid var(--border); }
.incident-table th { padding: 10px 16px; text-align: left; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-muted); white-space: nowrap; }
.incident-row { border-bottom: 1px solid var(--border); cursor: pointer; transition: background 0.1s; }
.incident-row:last-child { border-bottom: none; }
.incident-row:hover { background: var(--surface2); }
.incident-row td { padding: 12px 16px; }
.incident-row.row-P0 { border-left: 3px solid var(--p0); }
.incident-row.row-P1 { border-left: 3px solid var(--p1); }
.incident-row.row-P2 { border-left: 3px solid var(--p2); }
.comp-id { max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
.center { text-align: center; }
.muted { color: var(--text-muted); font-size: 12px; }
.last-updated { margin-top: 10px; font-size: 11px; color: var(--text-muted); text-align: right; }
</style>
