import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import SourceRefView from '@/views/SourceRefView.vue'
import ProofreadView from '@/views/ProofreadView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 原文参照与审校流程使用专用的长文浏览/句段核对工作台
    { path: '/source_ref', name: 'source-ref', component: SourceRefView },
    { path: '/proofread', name: 'proofread', component: ProofreadView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
