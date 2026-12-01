<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ApiError, getConsentText, type ConsentInput, type ConsentSubject, type ConsentText } from '@/api'
import { buildConsent, CONSENT_SUBJECT_LABELS } from '@/utils/consent'

// 展示后端提供的授权文案；勾选"不是公众人物"和授权声明后才向父组件给出可提交的 consent
const model = defineModel<ConsentInput | null>({ default: null })

const text = ref<ConsentText | null>(null)
const loadError = ref('')
const form = reactive({ subject: 'living_other' as ConsentSubject, agreed: false, notPublic: false })

const built = computed(() => buildConsent(text.value, form))
watch(built, (v) => (model.value = v), { immediate: true })

async function load() {
  loadError.value = ''
  try {
    text.value = await getConsentText()
  } catch (e) {
    loadError.value = e instanceof ApiError ? e.message : '授权文案加载失败，请重试。'
  }
}
onMounted(load)
</script>

<template>
  <div class="consent-form">
    <div v-if="loadError" class="error">
      {{ loadError }}
      <button class="small ghost" @click="load">重试</button>
    </div>
    <template v-else-if="text">
      <div class="notice" data-test="consent-text">{{ text.text }}</div>
      <label class="field" style="margin-top: 10px">
        <span>授权来源</span>
        <select v-model="form.subject">
          <option v-for="(label, k) in CONSENT_SUBJECT_LABELS" :key="k" :value="k">{{ label }}</option>
        </select>
      </label>
      <label class="field row">
        <input v-model="form.notPublic" type="checkbox" data-test="not-public" />
        <span style="margin: 0">该对象不是公众人物</span>
      </label>
      <label class="field row">
        <input v-model="form.agreed" type="checkbox" data-test="agreed" />
        <span style="margin: 0">我已阅读上述授权声明，并保证其属实。</span>
      </label>
    </template>
    <p v-else class="muted">授权文案加载中……</p>
  </div>
</template>
