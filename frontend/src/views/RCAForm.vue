<template>
  <div class="rca-page">
    <button class="btn btn-sm" style="margin-bottom:16px" @click="$router.back()">← Back</button>

    <div class="card rca-card">
      <div class="rca-page-header">
        <div>
          <h2 class="page-title">Root Cause Analysis</h2>
          <p class="rca-subtitle" v-if="incidentId">Incident <span class="mono">{{ incidentId }}</span></p>
        </div>
        <span class="badge badge-required">Required for Closure</span>
      </div>

      <div v-if="submitted" class="success-box">
        <div class="success-icon">✅</div>
        <div>
          <strong>RCA submitted successfully.</strong>
          <div style="font-size:12px;margin-top:4px;color:var(--text-muted)">
            MTTR: <span class="mono">{{ submittedMTTR }}</span>
          </div>
        </div>
        <button class="btn btn-sm" @click="$router.push('/')">← Dashboard</button>
      </div>

      <form v-else @submit.prevent="submit">
        <div v-if="apiError" class="error-box" style="margin-bottom:20px">{{ apiError }}</div>

        <!-- Time range -->
        <div class="form-row">
          <div class="form-group">
            <label class="form-label">Incident Start Time *</label>
            <input
              type="datetime-local"
              class="form-control"
              v-model="form.start_time"
              :class="{ 'input-error': errors.start_time }"
              required
            />
            <div class="field-error" v-if="errors.start_time">{{ errors.start_time }}</div>
          </div>
          <div class="form-group">
            <label class="form-label">Incident End Time *</label>
            <input
              type="datetime-local"
              class="form-control"
              v-model="form.end_time"
              :class="{ 'input-error': errors.end_time }"
              required
            />
            <div class="field-error" v-if="errors.end_time">{{ errors.end_time }}</div>
          </div>
        </div>

        <!-- MTTR Preview -->
        <div class="mttr-preview" v-if="mttrPreview">
          <span class="mttr-icon">⏱</span>
          MTTR Preview: <strong class="mono">{{ mttrPreview }}</strong>
        </div>

        <!-- Root Cause -->
        <div class="form-group">
          <label class="form-label">Root Cause Category *</label>
          <select class="form-control" v-model="form.root_cause" required :class="{ 'input-error': errors.root_cause }">
            <option value="" disabled>— Select root cause —</option>
            <option v-for="rc in rootCauses" :key="rc.value" :value="rc.value">
              {{ rc.label }}
            </option>
          </select>
          <div class="field-error" v-if="errors.root_cause">{{ errors.root_cause }}</div>
        </div>

        <!-- Fix Applied -->
        <div class="form-group">
          <label class="form-label">Fix Applied *</label>
          <textarea
            class="form-control"
            v-model="form.fix_applied"
            placeholder="Describe the fix that was applied to resolve the incident…"
            :class="{ 'input-error': errors.fix_applied }"
            rows="4"
            required
          ></textarea>
          <div class="char-count">{{ form.fix_applied.length }} / 2000</div>
          <div class="field-error" v-if="errors.fix_applied">{{ errors.fix_applied }}</div>
        </div>

        <!-- Prevention Steps -->
        <div class="form-group">
          <label class="form-label">Prevention Steps *</label>
          <textarea
            class="form-control"
            v-model="form.prevention_steps"
            placeholder="What steps will prevent this from recurring? (e.g. add circuit breaker, increase replica count…)"
            :class="{ 'input-error': errors.prevention_steps }"
            rows="4"
            required
          ></textarea>
          <div class="char-count">{{ form.prevention_steps.length }} / 2000</div>
          <div class="field-error" v-if="errors.prevention_steps">{{ errors.prevention_steps }}</div>
        </div>

        <!-- Submit -->
        <div class="form-actions">
          <button type="button" class="btn" @click="$router.back()">Cancel</button>
          <button type="submit" class="btn btn-primary" :disabled="submitting">
            <span v-if="submitting" class="spinner" style="width:13px;height:13px;border-width:1.5px"></span>
            {{ submitting ? 'Submitting…' : 'Submit RCA' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, inject } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api.js'

const route = useRoute()
const router = useRouter()
const showToast = inject('showToast')
const incidentId = route.params.id

const rootCauses = [
  { value: 'DATABASE_FAILURE', label: '🔴 Database Failure' },
  { value: 'CACHE_FAILURE', label: '🟡 Cache Failure' },
  { value: 'NETWORK_PARTITION', label: '🔴 Network Partition' },
  { value: 'MEMORY_EXHAUSTION', label: '🟡 Memory Exhaustion' },
  { value: 'CPU_SPIKE', label: '🟡 CPU Spike' },
  { value: 'DISK_FULL', label: '🔴 Disk Full' },
  { value: 'DEPENDENCY_TIMEOUT', label: '🟡 Dependency Timeout' },
  { value: 'CONFIGURATION_ERROR', label: '🟠 Configuration Error' },
  { value: 'DEPLOYMENT_ISSUE', label: '🟠 Deployment Issue' },
  { value: 'UNKNOWN', label: '⚪ Unknown' },
]

const form = ref({
  start_time: '',
  end_time: '',
  root_cause: '',
  fix_applied: '',
  prevention_steps: '',
})

const errors = ref({})
const submitting = ref(false)
const submitted = ref(false)
const submittedMTTR = ref('')
const apiError = ref('')

const mttrPreview = computed(() => {
  if (!form.value.start_time || !form.value.end_time) return null
  const diff = (new Date(form.value.end_time) - new Date(form.value.start_time)) / 1000
  if (diff <= 0) return null
  if (diff < 60) return `${Math.round(diff)}s`
  if (diff < 3600) return `${Math.round(diff / 60)}m ${Math.round(diff % 60)}s`
  return `${Math.floor(diff / 3600)}h ${Math.round((diff % 3600) / 60)}m`
})

function validate() {
  const e = {}
  if (!form.value.start_time) e.start_time = 'Start time is required'
  if (!form.value.end_time) e.end_time = 'End time is required'
  if (form.value.start_time && form.value.end_time) {
    if (new Date(form.value.end_time) <= new Date(form.value.start_time)) {
      e.end_time = 'End time must be after start time'
    }
  }
  if (!form.value.root_cause) e.root_cause = 'Root cause category is required'
  if (!form.value.fix_applied.trim()) e.fix_applied = 'Fix applied is required'
  if (form.value.fix_applied.length > 2000) e.fix_applied = 'Max 2000 characters'
  if (!form.value.prevention_steps.trim()) e.prevention_steps = 'Prevention steps are required'
  if (form.value.prevention_steps.length > 2000) e.prevention_steps = 'Max 2000 characters'
  errors.value = e
  return Object.keys(e).length === 0
}

async function submit() {
  apiError.value = ''
  if (!validate()) return
  submitting.value = true
  try {
    const payload = {
      ...form.value,
      start_time: new Date(form.value.start_time).toISOString(),
      end_time: new Date(form.value.end_time).toISOString(),
    }
    const { data } = await api.post(`/incidents/${incidentId}/rca`, payload)
    const mttr = data.mttr_seconds
    submittedMTTR.value = mttr < 60
      ? `${Math.round(mttr)}s`
      : mttr < 3600
        ? `${Math.round(mttr / 60)}m`
        : `${(mttr / 3600).toFixed(1)}h`
    submitted.value = true
    showToast('RCA submitted!', 'success')
  } catch (e) {
    apiError.value = e.message
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.rca-page { max-width: 760px; margin: 0 auto; }
.rca-card { padding: 28px; }
.rca-page-header { display: flex; align-items: flex-start; justify-content: space-between; margin-bottom: 28px; border-bottom: 1px solid var(--border); padding-bottom: 20px; }
.rca-subtitle { font-size: 12px; color: var(--text-muted); margin-top: 4px; }
.badge-required { background: rgba(239,68,68,0.1); color: var(--p0); border: 1px solid rgba(239,68,68,0.25); font-size: 11px; padding: 4px 10px; border-radius: 4px; font-weight: 600; letter-spacing: 0.05em; }

.form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }

.mttr-preview { background: var(--surface2); border: 1px solid var(--border); border-radius: var(--radius); padding: 10px 14px; font-size: 13px; color: var(--text-dim); margin-bottom: 16px; display: flex; align-items: center; gap: 8px; }
.mttr-icon { font-size: 16px; }

.char-count { font-size: 11px; color: var(--text-muted); text-align: right; margin-top: 4px; }
.input-error { border-color: var(--p0) !important; }
.field-error { font-size: 11px; color: var(--p0); margin-top: 4px; }

.form-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 24px; padding-top: 20px; border-top: 1px solid var(--border); }

.success-box { display: flex; align-items: center; gap: 16px; padding: 20px; background: rgba(34,197,94,0.08); border: 1px solid rgba(34,197,94,0.25); border-radius: var(--radius); }
.success-icon { font-size: 28px; }
</style>
