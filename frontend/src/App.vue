<template>
  <div class="app-shell">
    <aside class="app-side">
      <h1 class="app-title">AI 翻译质量核验台</h1>
      <nav class="nav-list">
        <RouterLink v-for="item in navItems" :key="item.path" :to="item.path" class="nav-item">
          {{ item.label }}
        </RouterLink>
      </nav>
    </aside>
    <main class="app-main">
      <header class="app-head">
        <span class="head-desc">AI 自动核验翻译质量并标注错误类型，支持人工审校与术语一致性管理。</span>
      </header>
      <RouterView :key="$route.path" />
    </main>
  </div>
</template>

<script setup lang="ts">
const navItems = [{ label: "运营概览", path: "/" }, { label: "译文登记", path: "/trans_entry" }, { label: "术语字典", path: "/term_dict" }, { label: "质量规则", path: "/quality_rule" }, { label: "错误标注", path: "/error_mark" }, { label: "核验记录", path: "/verify_log" }, { label: "核验批次", path: "/verify_batch" }, { label: "原文参照", path: "/source_ref" }, { label: "修正建议", path: "/fix_proposal" }, { label: "审校流程", path: "/proofread" }, { label: "质量统计", path: "/quality_stat" }, { label: "术语管理", path: "/term_mgmt" }, { label: "语种配置", path: "/lang_config" }, { label: "归档管理", path: "/archive3" }, { label: "通知模板", path: "/notify_tmpl3" }, { label: "访问控制", path: "/perm_cfg3" }, { label: "操作日志", path: "/tq_op_log" }, { label: "规则版本", path: "/rule_ver3" }, { label: "发布审核", path: "/pub_audit" }]
</script>
