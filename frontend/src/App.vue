<template>
  <div class="app">
    <header class="topbar">
      <div class="topbar-left">
        <span class="logo">⚡ IMS</span>
        <span class="logo-sub">Incident Management System</span>
      </div>
      <nav class="topbar-nav">
        <router-link to="/" class="nav-link">Dashboard</router-link>
      </nav>
      <div class="topbar-right">
        <span class="ws-indicator" :class="wsStatus">
          <span class="ws-dot"></span>
          {{ wsStatus === 'connected' ? 'Live' : wsStatus === 'connecting' ? 'Connecting…' : 'Offline' }}
        </span>
        <span class="metric">
          <span class="metric-val">{{ store.activeCount }}</span>
          <span class="metric-label">Active</span>
        </span>
        <span class="metric p0" v-if="store.p0Count > 0">
          <span class="metric-val">{{ store.p0Count }}</span>
          <span class="metric-label">P0</span>
        </span>
      </div>
    </header>

    <main class="main-content">
      <router-view />
    </main>

    <div v-if="toast" class="toast" :class="toast.type">{{ toast.message }}</div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, provide } from 'vue'
import { useIncidentStore } from './stores/incidents.js'

const store = useIncidentStore()
const wsStatus = ref('connecting')
const toast = ref(null)
let ws = null
let wsRetryTimer = null
let toastTimer = null

function showToast(message, type = 'info') {
  toast.value = { message, type }
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toast.value = null }, 3500)
}

provide('showToast', showToast)

function connectWS() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  ws = new WebSocket(`${proto}://${location.host}/ws`)

  ws.onopen = () => {
    wsStatus.value = 'connected'
  }

  ws.onmessage = (e) => {
    try {
      const msg = JSON.parse(e.data)
      if (msg.event === 'incident_updated' && msg.data) {
        store.upsertFromWS(msg.data)
        showToast(`Incident updated: ${msg.data.status}`, 'info')
      } else if (msg.event === 'rca_submitted') {
        store.fetchIncidents()
        showToast('RCA submitted successfully', 'success')
      } else if (msg.event === 'signal_processed' && msg.data?.is_new_incident) {
        store.fetchIncidents()
        showToast(`New incident created: ${msg.data.incident_id?.slice(0, 8)}…`, 'warning')
      }
    } catch {}
  }

  ws.onclose = () => {
    wsStatus.value = 'disconnected'
    wsRetryTimer = setTimeout(connectWS, 4000)
  }

  ws.onerror = () => {
    wsStatus.value = 'disconnected'
  }
}

onMounted(() => {
  store.fetchIncidents()
  connectWS()
})

onUnmounted(() => {
  ws?.close()
  clearTimeout(wsRetryTimer)
  clearTimeout(toastTimer)
})
</script>

<style>
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

:root {
  --bg: #0d0f14;
  --surface: #161a23;
  --surface2: #1e2330;
  --border: #2a2f3e;
  --text: #e2e8f0;
  --text-muted: #64748b;
  --text-dim: #94a3b8;
  --accent: #3b82f6;
  --accent-glow: rgba(59,130,246,0.15);
  --p0: #ef4444;
  --p0-bg: rgba(239,68,68,0.1);
  --p1: #f59e0b;
  --p1-bg: rgba(245,158,11,0.1);
  --p2: #22c55e;
  --p2-bg: rgba(34,197,94,0.1);
  --open: #3b82f6;
  --investigating: #f59e0b;
  --resolved: #22c55e;
  --closed: #64748b;
  --radius: 8px;
  --font-mono: 'JetBrains Mono', monospace;
  --font-ui: 'Inter', sans-serif;
}

html, body { height: 100%; background: var(--bg); color: var(--text); font-family: var(--font-ui); font-size: 14px; line-height: 1.5; }

a { color: inherit; text-decoration: none; }

.app { display: flex; flex-direction: column; min-height: 100vh; }

/* ── Topbar ── */
.topbar {
  display: flex; align-items: center; gap: 16px;
  padding: 0 24px; height: 52px;
  background: var(--surface); border-bottom: 1px solid var(--border);
  position: sticky; top: 0; z-index: 100;
}
.topbar-left { display: flex; align-items: center; gap: 10px; }
.logo { font-family: var(--font-mono); font-weight: 600; font-size: 15px; color: var(--accent); }
.logo-sub { font-size: 11px; color: var(--text-muted); letter-spacing: 0.05em; text-transform: uppercase; }
.topbar-nav { flex: 1; display: flex; gap: 4px; }
.nav-link { padding: 4px 12px; border-radius: var(--radius); color: var(--text-muted); font-size: 13px; transition: all 0.15s; }
.nav-link:hover, .nav-link.router-link-active { background: var(--surface2); color: var(--text); }
.topbar-right { display: flex; align-items: center; gap: 16px; }

/* WS indicator */
.ws-indicator { display: flex; align-items: center; gap: 6px; font-size: 11px; font-family: var(--font-mono); color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.05em; }
.ws-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--text-muted); }
.connected .ws-dot { background: var(--p2); box-shadow: 0 0 6px var(--p2); animation: pulse 2s infinite; }
.disconnected .ws-dot { background: var(--p0); }
@keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.4} }

/* Metrics */
.metric { display: flex; flex-direction: column; align-items: center; line-height: 1.2; }
.metric-val { font-family: var(--font-mono); font-size: 16px; font-weight: 600; color: var(--text); }
.metric-label { font-size: 9px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-muted); }
.metric.p0 .metric-val { color: var(--p0); }

/* ── Main ── */
.main-content { flex: 1; padding: 24px; max-width: 1280px; margin: 0 auto; width: 100%; }

/* ── Shared UI ── */
.card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); }
.page-header { display: flex; align-items: center; justify-content: space-between; margin-bottom: 20px; }
.page-title { font-size: 18px; font-weight: 600; }

/* Severity badges */
.badge { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 4px; font-family: var(--font-mono); font-size: 11px; font-weight: 600; letter-spacing: 0.05em; }
.badge-P0 { background: var(--p0-bg); color: var(--p0); border: 1px solid rgba(239,68,68,0.3); }
.badge-P1 { background: var(--p1-bg); color: var(--p1); border: 1px solid rgba(245,158,11,0.3); }
.badge-P2 { background: var(--p2-bg); color: var(--p2); border: 1px solid rgba(34,197,94,0.3); }

/* Status chips */
.status { display: inline-flex; align-items: center; gap: 5px; padding: 2px 10px; border-radius: 20px; font-size: 11px; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; }
.status::before { content:''; width:6px; height:6px; border-radius:50%; }
.status-OPEN { background: rgba(59,130,246,0.12); color: var(--open); }
.status-OPEN::before { background: var(--open); }
.status-INVESTIGATING { background: rgba(245,158,11,0.12); color: var(--investigating); }
.status-INVESTIGATING::before { background: var(--investigating); animation: pulse 1.5s infinite; }
.status-RESOLVED { background: rgba(34,197,94,0.12); color: var(--resolved); }
.status-RESOLVED::before { background: var(--resolved); }
.status-CLOSED { background: rgba(100,116,139,0.12); color: var(--closed); }
.status-CLOSED::before { background: var(--closed); }

/* Buttons */
.btn { display: inline-flex; align-items: center; gap: 6px; padding: 7px 14px; border-radius: var(--radius); border: 1px solid var(--border); background: var(--surface2); color: var(--text); font-size: 13px; font-family: var(--font-ui); cursor: pointer; transition: all 0.15s; }
.btn:hover { border-color: var(--accent); color: var(--accent); }
.btn:disabled { opacity: 0.4; cursor: not-allowed; }
.btn-primary { background: var(--accent); border-color: var(--accent); color: #fff; }
.btn-primary:hover { background: #2563eb; border-color: #2563eb; color: #fff; }
.btn-danger { background: rgba(239,68,68,0.1); border-color: rgba(239,68,68,0.3); color: var(--p0); }
.btn-danger:hover { background: rgba(239,68,68,0.2); }
.btn-sm { padding: 4px 10px; font-size: 12px; }

/* Forms */
.form-group { margin-bottom: 16px; }
.form-label { display: block; margin-bottom: 6px; font-size: 12px; font-weight: 500; color: var(--text-dim); text-transform: uppercase; letter-spacing: 0.06em; }
.form-control { width: 100%; padding: 8px 12px; background: var(--bg); border: 1px solid var(--border); border-radius: var(--radius); color: var(--text); font-family: var(--font-ui); font-size: 13px; transition: border-color 0.15s; }
.form-control:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-glow); }
textarea.form-control { resize: vertical; min-height: 80px; }
select.form-control { cursor: pointer; }
select.form-control option { background: var(--surface2); }

/* Error / empty states */
.error-box { background: rgba(239,68,68,0.08); border: 1px solid rgba(239,68,68,0.25); border-radius: var(--radius); padding: 12px 16px; color: var(--p0); font-size: 13px; }
.empty-state { text-align: center; padding: 60px 20px; color: var(--text-muted); }
.empty-state .icon { font-size: 40px; margin-bottom: 12px; }
.empty-state p { font-size: 14px; }

/* Loading */
.loading { display: flex; align-items: center; justify-content: center; padding: 48px; color: var(--text-muted); gap: 10px; }
.spinner { width: 18px; height: 18px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.7s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

/* Toast */
.toast { position: fixed; bottom: 24px; right: 24px; padding: 12px 18px; border-radius: var(--radius); font-size: 13px; font-weight: 500; z-index: 999; animation: slideIn 0.2s ease; box-shadow: 0 4px 24px rgba(0,0,0,0.4); }
.toast.info { background: var(--surface2); border: 1px solid var(--border); color: var(--text); }
.toast.success { background: rgba(34,197,94,0.15); border: 1px solid rgba(34,197,94,0.3); color: var(--p2); }
.toast.warning { background: rgba(245,158,11,0.15); border: 1px solid rgba(245,158,11,0.3); color: var(--p1); }
.toast.error { background: rgba(239,68,68,0.15); border: 1px solid rgba(239,68,68,0.3); color: var(--p0); }
@keyframes slideIn { from { transform: translateY(12px); opacity: 0; } to { transform: translateY(0); opacity: 1; } }

/* Mono text */
.mono { font-family: var(--font-mono); }
</style>
