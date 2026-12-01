<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  addConsent,
  addLifeEvent,
  addTrait,
  ApiError,
  confirmLifeEvent,
  createConversation,
  deleteLifeEvent,
  deleteTrait,
  getPersona,
  listConsent,
  listLifeEvents,
  listTraits,
  listVersions,
  MINOR_RELATIONS,
  revokeConsent,
  rollbackVersion,
  updateLifeEvent,
  updatePersona,
  type ConsentInput,
  type ConsentRecord,
  type ConsentSubject,
  type LifeEvent,
  type Persona,
  type PersonaVersion,
  type Trait,
  type TraitKind,
} from '@/api'
import ConsentForm from '@/components/ConsentForm.vue'
import { useAppStore } from '@/stores/app'
import { SOURCE_LABELS, sortTimeline } from '@/utils/timeline'

const route = useRoute()
const router = useRouter()
const app = useAppStore()
const id = route.params.id as string

const persona = ref<Persona | null>(null)
const traits = ref<Trait[]>([])
const events = ref<LifeEvent[]>([])
const consents = ref<ConsentRecord[]>([])
const versions = ref<PersonaVersion[]>([])
const error = ref('')

const TRAIT_KINDS: Record<TraitKind, string> = {
  behavior: '行为习惯',
  value: '价值观',
  preference: '偏好',
  boundary: '边界',
  never_say: '他不会说',
  catchphrase: '口头禅',
}
const SUBJECTS: Record<ConsentSubject, string> = {
  self: '本人',
  living_other: '在世的其他人（已同意）',
  authorized_representative: '有权人授权',
}

const sorted = computed(() => sortTimeline(events.value))
const sortedVersions = computed(() => [...versions.value].sort((a, b) => b.version - a.version))

async function run(fn: () => Promise<unknown>) {
  error.value = ''
  try {
    await fn()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '操作失败，请稍后重试。'
  }
}

async function loadAll() {
  await run(async () => {
    const [p, t, ev, c, v] = await Promise.all([
      getPersona(id),
      listTraits(id),
      listLifeEvents(id),
      listConsent(id),
      listVersions(id),
    ])
    persona.value = p
    fillInfo(p)
    traits.value = t
    events.value = ev
    consents.value = c
    versions.value = v
  })
}
onMounted(async () => {
  await app.loadStatus().catch(() => undefined)
  await loadAll()
})

// 基本信息
const info = reactive({
  name: '',
  relation_to_user: '',
  call_user_as: '',
  hometown: '',
  occupation: '',
  dialect: '',
  birth_year: '' as string | number,
})
function fillInfo(p: Persona) {
  info.name = p.name
  info.relation_to_user = p.relation_to_user
  info.call_user_as = p.call_user_as
  info.hometown = p.hometown ?? ''
  info.occupation = p.occupation ?? ''
  info.dialect = p.dialect ?? ''
  info.birth_year = p.birth_year ?? ''
}
const saveInfo = () =>
  run(async () => {
    const year = info.birth_year === '' ? null : Number(info.birth_year)
    persona.value = await updatePersona(id, {
      name: info.name.trim(),
      relation_to_user: info.relation_to_user.trim(),
      call_user_as: info.call_user_as.trim(),
      hometown: info.hometown.trim() || null,
      occupation: info.occupation.trim() || null,
      dialect: info.dialect.trim() || null,
      birth_year: year,
    })
    versions.value = await listVersions(id)
  })

// 性格条目
const newTrait = reactive({ kind: 'behavior' as TraitKind, text: '' })
const submitTrait = () =>
  run(async () => {
    if (!newTrait.text.trim()) return
    traits.value.push(await addTrait(id, newTrait.kind, newTrait.text.trim()))
    newTrait.text = ''
  })
const removeTrait = (t: Trait) =>
  run(async () => {
    await deleteTrait(t.id)
    traits.value = traits.value.filter((x) => x.id !== t.id)
  })

// 人生经历
const newEvent = reactive({
  summary: '',
  when_text: '',
  year_from: '' as string | number,
  year_to: '' as string | number,
  place: '',
  importance: 3,
})
const num = (v: string | number) => (v === '' ? null : Number(v))
const submitEvent = () =>
  run(async () => {
    if (!newEvent.summary.trim()) return
    events.value.push(
      await addLifeEvent(id, {
        summary: newEvent.summary.trim(),
        when_text: newEvent.when_text.trim() || null,
        year_from: num(newEvent.year_from),
        year_to: num(newEvent.year_to),
        place: newEvent.place.trim() || null,
        importance: newEvent.importance,
        source_type: 'user_told',
        confirmed: true,
      }),
    )
    Object.assign(newEvent, { summary: '', when_text: '', year_from: '', year_to: '', place: '' })
  })

const editing = ref<string | null>(null)
const draft = reactive({ summary: '', when_text: '', year_from: '' as string | number, place: '' })
function startEdit(e: LifeEvent) {
  editing.value = e.id ?? null
  draft.summary = e.summary
  draft.when_text = e.when_text ?? ''
  draft.year_from = e.year_from ?? ''
  draft.place = e.place ?? ''
}
const saveEdit = (e: LifeEvent) =>
  run(async () => {
    if (!e.id) return
    const updated = await updateLifeEvent(e.id, {
      summary: draft.summary.trim(),
      when_text: draft.when_text.trim() || null,
      year_from: num(draft.year_from),
      place: draft.place.trim() || null,
    })
    Object.assign(e, updated)
    editing.value = null
  })
const confirmEvent = (e: LifeEvent) =>
  run(async () => {
    if (!e.id) return
    Object.assign(e, await confirmLifeEvent(e.id))
  })
const removeEvent = (e: LifeEvent) =>
  run(async () => {
    if (!e.id || !window.confirm('确定删除这条经历吗？删除后人物将不再记得它。')) return
    await deleteLifeEvent(e.id)
    events.value = events.value.filter((x) => x.id !== e.id)
  })

function yearText(e: LifeEvent): string {
  if (e.when_text) return e.when_text
  if (e.year_from && e.year_to && e.year_to !== e.year_from) return `${e.year_from}–${e.year_to}`
  if (e.year_from) return `${e.year_from} 年`
  return '时间不详'
}

// 授权
const newConsent = ref<ConsentInput | null>(null)
const consentFormKey = ref(0)
const submitConsent = () =>
  run(async () => {
    if (!newConsent.value) return
    consents.value.push(await addConsent(id, newConsent.value))
    // 重新挂载授权表单，清掉勾选状态
    consentFormKey.value += 1
  })
const revoke = (c: ConsentRecord) =>
  run(async () => {
    if (!window.confirm('撤销授权后，建议同时删除该人物的资料。确定撤销吗？')) return
    Object.assign(c, await revokeConsent(c.id))
  })

// 版本
const rollback = (v: PersonaVersion) =>
  run(async () => {
    if (!window.confirm(`确定回滚到版本 ${v.version} 吗？当前设定将被替换（会保留一条新版本记录）。`)) return
    await rollbackVersion(id, v.version)
    await loadAll()
  })

const startChat = () =>
  run(async () => {
    const conv = await createConversation(id)
    router.push({ name: 'chat', params: { conversationId: conv.id }, query: { persona: id } })
  })

const fmt = (s: string) => new Date(s).toLocaleString()
</script>

<template>
  <main class="page">
    <div class="row">
      <RouterLink to="/">‹ 返回</RouterLink>
      <span class="grow"></span>
      <button @click="startChat">开始对话</button>
    </div>
    <h1>人物档案{{ persona ? `：${persona.name}` : '' }}</h1>
    <div v-if="error" class="error">{{ error }}</div>

    <template v-if="persona">
      <section class="card">
        <h2>基本信息</h2>
        <div class="row">
          <label class="field grow"><span>名字</span><input v-model="info.name" type="text" /></label>
          <label class="field grow">
            <span>与你的关系</span>
            <select v-if="app.isMinor" v-model="info.relation_to_user">
              <option v-if="!MINOR_RELATIONS.some((r) => r === info.relation_to_user)" :value="info.relation_to_user" disabled>
                {{ info.relation_to_user }}（当前模式下不可用，请改选）
              </option>
              <option v-for="r in MINOR_RELATIONS" :key="r" :value="r">{{ r }}</option>
            </select>
            <input v-else v-model="info.relation_to_user" type="text" />
          </label>
          <label class="field grow"><span>对你的称呼</span><input v-model="info.call_user_as" type="text" /></label>
        </div>
        <div class="row">
          <label class="field grow"><span>出生年份</span><input v-model="info.birth_year" type="number" /></label>
          <label class="field grow"><span>籍贯</span><input v-model="info.hometown" type="text" /></label>
          <label class="field grow"><span>职业</span><input v-model="info.occupation" type="text" /></label>
          <label class="field grow"><span>方言</span><input v-model="info.dialect" type="text" /></label>
        </div>
        <button @click="saveInfo">保存</button>
      </section>

      <section class="card">
        <h2>性格与说话风格</h2>
        <div v-for="(label, kind) in TRAIT_KINDS" :key="kind">
          <template v-if="traits.some((t) => t.kind === kind)">
            <div class="muted">{{ label }}</div>
            <div class="row" style="margin-bottom: 8px">
              <span v-for="t in traits.filter((x) => x.kind === kind)" :key="t.id" class="tag">
                {{ t.text }}
                <a href="#" title="删除" @click.prevent="removeTrait(t)">×</a>
              </span>
            </div>
          </template>
        </div>
        <p v-if="traits.length === 0" class="muted">暂无条目。</p>
        <div class="row">
          <select v-model="newTrait.kind" style="width: auto">
            <option v-for="(label, kind) in TRAIT_KINDS" :key="kind" :value="kind">{{ label }}</option>
          </select>
          <input v-model="newTrait.text" class="grow" type="text" placeholder="例如：遇到抱怨先沉默一下，再说“慢慢来”" @keyup.enter="submitTrait" />
          <button @click="submitTrait">添加</button>
        </div>
      </section>

      <section class="card">
        <h2>人生经历时间线</h2>
        <p class="muted">
          只有你确认过或亲口讲述的经历，人物才会当作事实陈述；待确认的内容不会被当作事实。
        </p>
        <div class="timeline">
          <div
            v-for="(e, i) in sorted"
            :key="e.id ?? i"
            class="timeline-item"
            :class="{ pending: !e.confirmed }"
          >
            <template v-if="editing && editing === e.id">
              <div class="row">
                <input v-model="draft.when_text" class="grow" type="text" placeholder="时间（可模糊）" />
                <input v-model="draft.year_from" type="number" placeholder="年份" style="width: 100px" />
                <input v-model="draft.place" class="grow" type="text" placeholder="地点" />
              </div>
              <textarea v-model="draft.summary" rows="2" style="margin: 6px 0"></textarea>
              <div class="row">
                <button class="small" @click="saveEdit(e)">保存</button>
                <button class="small ghost" @click="editing = null">取消</button>
              </div>
            </template>
            <template v-else>
              <div>
                <strong>{{ yearText(e) }}</strong>
                <span v-if="e.place" class="muted">　{{ e.place }}</span>
              </div>
              <div>{{ e.summary }}</div>
              <div class="row" style="margin-top: 4px">
                <span class="badge">{{ SOURCE_LABELS[e.source_type] ?? e.source_type }}</span>
                <span class="badge" :class="e.confirmed ? 'ok' : 'warn'">
                  {{ e.confirmed ? '已确认' : '待确认' }}
                </span>
                <button v-if="!e.confirmed" class="small" @click="confirmEvent(e)">确认</button>
                <button class="small ghost" @click="startEdit(e)">编辑</button>
                <button class="small danger" @click="removeEvent(e)">删除</button>
              </div>
            </template>
          </div>
          <p v-if="events.length === 0" class="muted">还没有记录经历。</p>
        </div>

        <h2 style="margin-top: 16px">添加经历</h2>
        <div class="row">
          <input v-model="newEvent.when_text" class="grow" type="text" placeholder="时间原话，如“大概八十年代初”" />
          <input v-model="newEvent.year_from" type="number" placeholder="起始年" style="width: 100px" />
          <input v-model="newEvent.year_to" type="number" placeholder="结束年" style="width: 100px" />
          <input v-model="newEvent.place" class="grow" type="text" placeholder="地点" />
        </div>
        <textarea v-model="newEvent.summary" rows="2" placeholder="用一句话写下事实" style="margin: 6px 0"></textarea>
        <div class="row">
          <label class="muted">重要度
            <select v-model.number="newEvent.importance" style="width: auto">
              <option v-for="n in 5" :key="n" :value="n">{{ n }}</option>
            </select>
          </label>
          <button @click="submitEvent">添加</button>
        </div>
      </section>

      <section class="card">
        <h2>授权记录</h2>
        <div v-for="c in consents" :key="c.id" class="row" style="margin-bottom: 6px">
          <span class="badge">{{ SUBJECTS[c.subject_type] }}</span>
          <span class="grow muted">{{ c.statement_text }}（{{ fmt(c.recorded_at) }}）</span>
          <span v-if="c.revoked_at" class="badge warn">已撤销 {{ fmt(c.revoked_at) }}</span>
          <button v-else class="small danger" @click="revoke(c)">撤销</button>
        </div>
        <p v-if="consents.length === 0" class="notice">还没有授权记录，请先补充授权声明。</p>
        <ConsentForm :key="consentFormKey" v-model="newConsent" />
        <button :disabled="!newConsent" @click="submitConsent">记录授权</button>
      </section>

      <section class="card">
        <h2>版本历史</h2>
        <div v-for="v in sortedVersions" :key="v.id" class="row" style="margin-bottom: 6px">
          <strong>v{{ v.version }}</strong>
          <span class="grow muted">{{ fmt(v.created_at) }}　{{ v.reason ?? '' }}</span>
          <span v-if="v.version === persona.version" class="badge ok">当前</span>
          <button v-else class="small ghost" @click="rollback(v)">回滚到此版本</button>
        </div>
        <p v-if="versions.length === 0" class="muted">暂无版本记录。</p>
      </section>
    </template>
  </main>
</template>
