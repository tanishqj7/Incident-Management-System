import { createRouter, createWebHistory } from 'vue-router'
import IncidentList from '../views/IncidentList.vue'
import IncidentDetail from '../views/IncidentDetail.vue'
import RCAForm from '../views/RCAForm.vue'

const routes = [
  { path: '/', component: IncidentList, name: 'incidents' },
  { path: '/incidents/:id', component: IncidentDetail, name: 'incident-detail' },
  { path: '/incidents/:id/rca', component: RCAForm, name: 'rca-form' },
]

export default createRouter({
  history: createWebHistory(),
  routes,
})
