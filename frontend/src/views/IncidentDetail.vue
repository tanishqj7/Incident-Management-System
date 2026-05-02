<template>
  <div>
    <!-- Back -->
    <button class="btn btn-sm" style="margin-bottom:16px" @click="$router.back()">← Back</button>

    <div v-if="loading" class="loading"><span class="spinner"></span> Loading…</div>
    <div v-else-if="error" class="error-box">{{ error }}</div>

    <template v-else-if="incident">
      <!-- Header card -->
      <div class="card detail-header" :class="'sev-' + incident.severity">
        <div class="detail-meta">
          <span class="badge" :class="'badge-' + incident.severity" style="font-size:14px;padding:4px 12px">{{ incident.severity }}</span>
          <span class="status" :class="'status-' + incident.status">{{ incident.status }}</span>
        </div>
        <h2 class="detail-title mono">{{ incident.component_id }}</h2>
        <div class="detail-id mono">ID: {{ incident.id }}</div>

        <div class="detail-stats">
          <div class="ds-item">
            <div class="ds-val">{{ incident.signal_count }}</div>
            <div class="ds-label">Total Signals</div>
          </div>
          <div class="ds-item">
            <div class="ds-val">{{ formatMTTR(incident.mttr_seconds) }}</div>
            <div class="ds-label">MTTR</div>
          </div>
          <div class="ds-item">
            <div class="ds-val">{{ formatDate(incident.created_at) }}</div>
            <div class="ds-label">Created</div>
          </div>
          <div class="ds-item">
            <div class="ds-val">{{ formatDate(incident.updated_at) }}</div>
            <div class="ds-label">Updated</div>
          </div>
        </div>

        <!-- Actions -->
        <div class="detail-actions" v-if="incident.status !== 'CLOSED'">
          <button
            class="btn btn-primary"
            @click="advance"
            :disabled="transitioning || (incident.status === 'RESOLVED' && !incident.rca_id)"
            :title="incident.status === 'RESOLVED' && !incident.rca_id ? 'Submit RCA before closing' : ''"
          >
            <span v-if="transitioning" class="spinner" style="width:13px;height:13px;border-width:1.5px"></span>
            {{ nextLabel }}
          </button>
          <router-link
            v-if="incident.status === 'RESOLVED' && !incident.rca_id"
            :to="`/incidents/${incident.id}/rca`"
            class="btn btn-primary"
          >+ Submit RCA</router-link>
          <span v-if="incident.status === 'RESOLVED' && !incident.rca_id" class="rca-warn">
            ⚠ RCA required before closure
          </span>
        </div>
      </div>

      <!-- RCA summary if exists -->
      <div v-if="incident.rca" class="card rca-summary">
        <div class="section-title">✅ Root Cause Analysis</div>
        <div class="rca-grid">
          <div class="rca-item">
            <div class="rca-label">Root Cause</div>
            <div class="rca-val mono">{{ incident.rca.root_cause }}</div>
          </div>
          <div class="rca-item">
            <div class="rca-label">Start Time</div>
            <div class="rca-val mono">{{ formatDate(incident.rca.start_time) }}</div>
          </div>
          <div class="rca-item">
            <div class="rca-label">End Time</div>
            <div class="rca-val mono">{{ formatDate(incident.rca.end_time) }}</div>
          </div>
          <div class="rca-item full">
            <div class="rca-label">Fix Applied</div>
            <div class="rca-val">{{ incident.rca.fix_applied }}</div>
          </div>
          <div class="rca-item full">
            <div class="rca-label">Prevention Steps</div>
            <div class="rca-val">{{ incident.rca.prevention_steps }}</div>
          </div>
        </div>
      </div>

      <!-- Signals -->
      <div class="card signals-card">
        <div class="section-title">
          Signal Log
          <span class="signal-count">{{ incident.signals?.length || 0 }} most recent</span>
        </div>
        <div v-if="!incident.signals?.length" class="empty-state" style="padding:24px">
          <p>No signals linked yet.</p>
        </div>
        <div v-else class="signals-list">
          <div v-for="sig in incident.signals" :key="sig._id" class="signal-row" :class="'sig-' + sig.severity">
            <span class="badge" :class="'badge-' + sig.severity">{{ sig.severity }}</span>
            <span class="sig-msg">{{ sig.message }}</span>
            <span class="sig-time mono">{{ formatDate(sig.received_at) }}</span>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, inject } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useIncidentStore } from '../stores/incidents.js'
import api from '../api.js'

const route = useRoute()
const router = useRouter()
const store = useIncidentStore()
const showToast = inject('showToast')

const incident = ref(null)
const loading = ref(true)
const error = ref(null)
const transitioning = ref(false)

const NEXT = { OPEN: 'INVESTIGATING', INVESTIGATING: 'RESOLVED', RESOLVED: 'CLOSED' }
const NEXT_LABEL_MAP = { OPEN: '→ Start Investigating', INVESTIGATING: '→ Mark Resolved', RESOLVED: '→ Close Incident' }
const nextLabel = computed(() => NEXT_LABEL_MAP[incident.value?.status] || '')

async function load() {
  loading.value = true
  error.value = null
  try {
    const { data } = await api.get(`/incidents/${route.params.id}`)
    incident.value = data
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function advance() {
  if (!NEXT[incident.value.status]) return
  transitioning.value = true
  try {
    const updated = await store.updateStatus(incident.value.id, NEXT[incident.value.status])
    incident.value = { ...incident.value, ...updated }
    showToast(`Status → ${updated.status}`, 'success')
  } catch (e) {
    showToast(e.message, 'error')
  } finally {
    transitioning.value = false
  }
}

function formatMTTR(s) {
  if (!s) return '—'
  if (s < 60) return `${Math.round(s)}s`
  if (s < 3600) return `${Math.round(s/60)}m`
  return `${(s/3600).toFixed(1)}h`
}

function formatDate(ts) {
  if (!ts) return '—'
  return new Date(ts).toLocaleString()
}

onMounted(load)
</script>

<style scoped>
.detail-header {
  padding: 24px;
  margin-bottom: 16px;
  border-left: 4px solid var(--border);
}
.sev-P0 { border-left-color: var(--p0); }
.sev-P1 { border-left-color: var(--p1); }
.sev-P2 { border-left-color: var(--p2); }
.detail-meta { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.detail-title { font-size: 20px; font-weight: 600; margin-bottom: 4px; }
.detail-id { font-size: 11px; color: var(--text-muted); margin-bottom: 20px; }
.detail-stats { display: flex; gap: 32px; flex-wrap: wrap; margin-bottom: 20px; }
.ds-item {}
.ds-val { font-family: var(--font-mono); font-size: 18px; font-weight: 600; }
.ds-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.07em; color: var(--text-muted); margin-top: 2px; }
.detail-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.rca-warn { font-size: 12px; color: var(--p1); }

.rca-summary { padding: 20px; margin-bottom: 16px; border-left: 4px solid var(--p2); }
.section-title { font-size: 13px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.07em; color: var(--text-muted); margin-bottom: 14px; display: flex; align-items: center; justify-content: space-between; }
.signal-count { font-weight: 400; font-size: 11px; }
.rca-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 14px; }
.rca-item.full { grid-column: 1 / -1; }
.rca-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.07em; color: var(--text-muted); margin-bottom: 4px; }
.rca-val { font-size: 13px; }

.signals-card { padding: 20px; }
.signals-list { display: flex; flex-direction: column; gap: 1px; max-height: 420px; overflow-y: auto; }
.signal-row {
  display: grid; grid-template-columns: 50px 1fr auto;
  align-items: center; gap: 12px;
  padding: 8px 12px; border-radius: 4px;
  background: var(--bg);
}
.signal-row:hover { background: var(--surface2); }
.sig-msg { font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sig-time { font-size: 11px; color: var(--text-muted); white-space: nowrap; }
</style>
