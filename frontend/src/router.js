import { createRouter, createWebHashHistory } from 'vue-router'
import UserCards from './components/UserCards.vue'
import UserDetail from './components/UserDetail.vue'
import SearchPage from './components/SearchPage.vue'

const routes = [
  { path: '/', name: 'home', component: UserCards },
  { path: '/user/:uid', name: 'user', component: UserDetail, props: true },
  { path: '/user/:uid/:filename', name: 'user-highlight', component: UserDetail, props: true },
  { path: '/favorites', name: 'favorites', component: UserDetail, props: { favMode: true } },
  { path: '/search', name: 'search', component: SearchPage },
]

export default createRouter({
  history: createWebHashHistory(),
  routes,
})
