<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import {
  ApiError,
  createConversation,
  listPersonas,
  MINOR_RELATIONS,
  quickCreatePersona,
  type ConsentInput,
  type Persona,
} from '@/api'
import ConsentForm from '@/components/ConsentForm.vue'
import { useAppStore } from '@/stores/app'

const router = useRouter()
const app = useAppStore()
const personas = ref<Persona[]>([])
const listError = ref('')
const error = ref('')
const submitting = ref(false)

const TAGS = [
  '温柔', '幽默', '严肃', '爱唠叨', '沉默寡言', '乐观', '固执', '细心',
  '节俭', '直爽', '好脾气', '爱操心', '爱讲道理', '嘴硬心软',
]
const form = ref({
  name: '',
  relation_to_user: '',
  call_user_as: '',
  tags: [] as string[],
  catchphrase: '',
})
// 由 ConsentForm 在文案已展示且两项勾选后给出；为 null 时不允许提交
const consent = ref<ConsentInput | null>(null)

const canSubmit = computed(
  () =>
    form.value.name.trim() &&
    form.value.relation_to_user.trim() &&
    form.value.call_user_as.trim() &&
    form.value.tags.length > 0 &&
    consent.value &&
    !submitting.value,
)

function toggleTag(tag: string) {
  const tags = form.value.tags
  const i = tags.indexOf(tag)
  if (i >= 0) tags.splice(i, 1)
  else if (tags.length < 8) tags.push(tag)
}

onMounted(async () => {
  try {
    await app.loadStatus()
  } catch {
    // 状态不可用时按成人表单展示，提交时由后端再校验
  }
  try {
    personas.value = await listPersonas()
  } catch (e) {
    listError.value = e instanceof ApiError ? e.message : '加载人物列表失败。'
  }
})

async function submit() {
  error.value = ''
  submitting.value = true
  try {
    const f = form.value
    if (!consent.value) return
    // 授权声明随创建请求一并提交，后端在同一事务里写入授权记录
    const persona = await quickCreatePersona({
      name: f.name.trim(),
      relation_to_user: f.relation_to_user.trim(),
      call_user_as: f.call_user_as.trim(),
      tags: f.tags,
      catchphrase: f.catchphrase.trim() || undefined,
      consent: consent.value,
    })
    const conv = await createConversation(persona.id)
    router.push({ name: 'chat', params: { conversationId: conv.id }, query: { persona: persona.id } })
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '创建失败，请稍后重试。'
  } finally {
    submitting.value = false
  }
}

async function openChat(p: Persona) {
  try {
    const conv = await createConversation(p.id)
    router.push({ name: 'chat', params: { conversationId: conv.id }, query: { persona: p.id } })
  } catch (e) {
    listError.value = e instanceof ApiError ? e.message : '无法开始对话。'
  }
}
</script>

<template>
  <main class="page">
    <h1>人物</h1>
    <div v-if="listError" class="error">{{ listError }}</div>
    <div v-if="personas.length === 0 && !listError" class="muted card">
      还没有人物，请在下方快速创建。
    </div>
    <div v-for="p in personas" :key="p.id" class="card row">
      <div class="grow">
        <strong>{{ p.name }}</strong>
        <span class="muted">　{{ p.relation_to_user }}</span>
      </div>
      <button @click="openChat(p)">对话</button>
      <RouterLink :to="`/persona/${p.id}`">档案</RouterLink>
    </div>

    <section class="card">
      <h2>快速创建</h2>
      <div class="row">
        <label class="field grow"><span>名字</span><input v-model="form.name" type="text" /></label>
        <label class="field grow">
          <span>与你的关系</span>
          <!-- 未成年人模式：关系为白名单下拉，不提供亲属与伴侣类选项 -->
          <select v-if="app.isMinor" v-model="form.relation_to_user" data-test="relation-select">
            <option value="" disabled>请选择</option>
            <option v-for="r in MINOR_RELATIONS" :key="r" :value="r">{{ r }}</option>
          </select>
          <input v-else v-model="form.relation_to_user" type="text" placeholder="例如 朋友、同事" />
        </label>
        <label class="field grow">
          <span>对你的称呼</span>
          <input v-model="form.call_user_as" type="text" placeholder="例如 小明" />
        </label>
      </div>
      <div class="field">
        <span class="muted">性格标签（建议 5 到 8 个，最多 8 个，已选 {{ form.tags.length }}）</span>
        <div class="row" style="margin-top: 6px">
          <span
            v-for="t in TAGS"
            :key="t"
            class="tag"
            :class="{ on: form.tags.includes(t) }"
            @click="toggleTag(t)"
          >
            {{ t }}
          </span>
        </div>
      </div>
      <label class="field">
        <span>口头禅（选填，一句他常说的话）</span>
        <input v-model="form.catchphrase" type="text" />
      </label>
      <h3 style="margin: 12px 0 6px">授权声明</h3>
      <ConsentForm v-model="consent" />
      <div v-if="error" class="error">{{ error }}</div>
      <button :disabled="!canSubmit" @click="submit">
        {{ submitting ? '创建中……' : '创建并开始对话' }}
      </button>
    </section>
  </main>
</template>
