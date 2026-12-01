<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ApiError,
  getHardware,
  getProviders,
  saveConfig,
  submitCloudConsent,
  submitDeclaration,
  testProvider,
  type Hardware,
  type ProviderHealth,
  type ProviderKind,
  type ProviderLists,
  type SetupMode,
} from '@/api'
import DataPanel from '@/components/DataPanel.vue'
import { useAppStore } from '@/stores/app'
import { cloudTargets } from '@/utils/cloud'
import { buildDeclaration } from '@/utils/declaration'

const router = useRouter()
const app = useAppStore()

const STEPS = ['硬件检测', '选择模式', '模型服务', '年龄与协议', '完成']
const MODE_LABELS: Record<SetupMode, string> = {
  cloud: '云模式（无需显卡，调用云端模型）',
  local: '本地模式（需显存 8GB 以上，数据不出本机）',
  demo: '演示模式（不需要密钥，回复为固定演示内容）',
}

const step = ref(0)
const loading = ref(false)
const error = ref('')
const hardware = ref<Hardware | null>(null)
const providers = ref<ProviderLists | null>(null)
const mode = ref<SetupMode>('demo')

const form = reactive({
  llm_provider: 'echo',
  llm_base_url: '',
  llm_api_key: '',
  llm_model: '',
  tts_provider: 'stub',
  asr_provider: 'stub',
  embedding_provider: 'hash',
})
const tests = reactive<Partial<Record<ProviderKind, ProviderHealth>>>({})
const testing = ref<ProviderKind | null>(null)
const keySaved = ref(false)

const declaration = reactive({
  age_group: 'adult' as 'adult' | 'minor',
  agreed: false,
  emergency_contact: '',
})
// 已声明为未成年人后，改回成人只能走带二次确认的入口
const downgradeOpen = ref(false)
const downgradeConfirmed = ref(false)

// 云端同意：非本机地址必须勾选后才能保存；echo/演示与本机地址不产生目标
const targets = computed(() => cloudTargets(form))
const cloudHosts = computed(() => [...new Set(targets.value.map((t) => t.host))])
const cloudAgreed = ref(false)
watch(cloudHosts, () => (cloudAgreed.value = false))

async function confirmDowngrade() {
  error.value = ''
  const built = buildDeclaration(
    { age_group: 'adult', agreed: true, emergency_contact: '' },
    { confirmDowngrade: true },
  )
  if (!built.ok) {
    error.value = built.error
    return
  }
  loading.value = true
  try {
    await submitDeclaration(built.value)
    await app.loadStatus(true)
    downgradeOpen.value = false
    downgradeConfirmed.value = false
  } catch (e) {
    error.value = errText(e)
  } finally {
    loading.value = false
  }
}

const errText = (e: unknown) => (e instanceof ApiError ? e.message : '操作失败，请重试。')

async function init() {
  error.value = ''
  loading.value = true
  try {
    ;[hardware.value, providers.value] = await Promise.all([getHardware(), getProviders()])
    mode.value = hardware.value.recommended_mode
    applyMode()
  } catch (e) {
    error.value = errText(e)
  } finally {
    loading.value = false
  }
}
onMounted(init)

/** 按模式给出 Provider 默认值，用户仍可在下一步修改 */
function applyMode() {
  if (mode.value === 'demo') {
    form.llm_provider = 'echo'
    form.llm_base_url = ''
  } else {
    form.llm_provider = 'openai_compat'
    form.llm_base_url = mode.value === 'local' ? 'http://127.0.0.1:11434/v1' : ''
  }
}

const needsRemote = computed(() => form.llm_provider !== 'echo')
const gpuText = computed(() =>
  hardware.value?.gpu
    ? `${hardware.value.gpu}${hardware.value.vram_gb ? `（显存 ${hardware.value.vram_gb} GB）` : ''}`
    : '未检测到独立显卡',
)

const providerField: Record<ProviderKind, keyof typeof form> = {
  llm: 'llm_provider',
  tts: 'tts_provider',
  asr: 'asr_provider',
  embedding: 'embedding_provider',
}
const KIND_LABELS: Record<ProviderKind, string> = {
  llm: '对话模型（LLM）',
  tts: '语音合成（TTS）',
  asr: '语音识别（ASR）',
  embedding: '向量模型（Embedding）',
}

function requiresText(kind: ProviderKind): string {
  const info = providers.value?.[kind].find((p) => p.name === form[providerField[kind]])
  if (!info) return ''
  const parts = [info.requires.network ? '需要联网' : '无需联网']
  if (info.requires.gpu) parts.push('需要显卡')
  if (info.requires.license_note) parts.push(info.requires.license_note)
  return parts.join('；')
}

async function runTest(kind: ProviderKind) {
  testing.value = kind
  delete tests[kind]
  try {
    tests[kind] = await testProvider(kind, form[providerField[kind]], { ...form })
  } catch (e) {
    tests[kind] = { ok: false, detail: errText(e), latency_ms: null }
  } finally {
    testing.value = null
  }
}

async function saveProviders() {
  error.value = ''
  loading.value = true
  try {
    await saveConfig({ ...form })
    // 逐项记录云端同意（服务类型、主机、数据类别）
    for (const t of targets.value) await submitCloudConsent(t)
    // 保存后不再保留密钥明文
    keySaved.value = Boolean(form.llm_api_key)
    form.llm_api_key = ''
    step.value = 3
  } catch (e) {
    error.value = errText(e)
  } finally {
    loading.value = false
  }
}

async function finish() {
  error.value = ''
  loading.value = true
  try {
    if (!app.isMinor) {
      const built = buildDeclaration(declaration)
      if (!built.ok) {
        error.value = built.error
        return
      }
      await submitDeclaration(built.value)
      await app.loadStatus(true)
    }
    step.value = 4
  } catch (e) {
    error.value = errText(e)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main class="page">
    <h1>首次运行向导</h1>
    <div class="steps">
      <span v-for="(s, i) in STEPS" :key="s" :class="{ active: i === step }">
        {{ i + 1 }}. {{ s }}{{ i < STEPS.length - 1 ? ' ›' : '' }}
      </span>
    </div>

    <div v-if="error" class="error">
      {{ error }}
      <button v-if="!hardware" class="small ghost" @click="init">重试</button>
    </div>

    <section v-if="step === 0" class="card">
      <h2>硬件检测</h2>
      <p v-if="loading" class="muted">检测中……</p>
      <ul v-else-if="hardware">
        <li>显卡：{{ gpuText }}</li>
        <li>CPU 核心数：{{ hardware.cpu_cores }}</li>
        <li>内存：{{ hardware.ram_gb }} GB</li>
        <li>推荐模式：{{ MODE_LABELS[hardware.recommended_mode] }}</li>
      </ul>
      <button :disabled="!hardware" @click="step = 1">下一步</button>
    </section>

    <section v-if="step === 1" class="card">
      <h2>选择模式</h2>
      <label v-for="(label, m) in MODE_LABELS" :key="m" class="field row">
        <input v-model="mode" type="radio" name="mode" :value="m" @change="applyMode" />
        <span style="margin: 0">
          {{ label }}<template v-if="hardware?.recommended_mode === m">（推荐）</template>
        </span>
      </label>
      <div class="row">
        <button class="ghost" @click="step = 0">上一步</button>
        <button @click="step = 2">下一步</button>
      </div>
    </section>

    <section v-if="step === 2 && providers" class="card">
      <h2>模型服务</h2>
      <p class="muted">
        选择云端服务时，你输入的对话内容与人物档案会发送到该服务商。API Key 只保存在本机，保存后不会再显示。
      </p>
      <div v-for="kind in ['llm', 'tts', 'asr', 'embedding'] as ProviderKind[]" :key="kind">
        <label class="field">
          <span>{{ KIND_LABELS[kind] }}</span>
          <div class="row">
            <select v-model="form[providerField[kind]]" class="grow" style="width: auto">
              <option v-for="p in providers[kind]" :key="p.name" :value="p.name">
                {{ p.name }}
              </option>
            </select>
            <button class="ghost small" :disabled="testing === kind" @click="runTest(kind)">
              {{ testing === kind ? '测试中……' : '测试连接' }}
            </button>
          </div>
        </label>
        <div class="muted">{{ requiresText(kind) }}</div>
        <div v-if="tests[kind]" :class="tests[kind]?.ok ? 'notice ok' : 'error'">
          {{ tests[kind]?.ok ? '连接成功' : '连接失败' }}：{{ tests[kind]?.detail }}
          <template v-if="tests[kind]?.latency_ms != null">
            （{{ Math.round(tests[kind]!.latency_ms!) }} ms）
          </template>
        </div>

        <template v-if="kind === 'llm' && needsRemote">
          <label class="field">
            <span>服务地址（Base URL）</span>
            <input v-model="form.llm_base_url" type="text" placeholder="例如 https://api.deepseek.com/v1" />
          </label>
          <label class="field">
            <span>API Key{{ keySaved ? '（已保存，留空则保持不变）' : '' }}</span>
            <input v-model="form.llm_api_key" type="password" autocomplete="off" />
          </label>
          <label class="field">
            <span>模型名</span>
            <input v-model="form.llm_model" type="text" placeholder="例如 deepseek-chat" />
          </label>
        </template>
        <hr style="border: none; border-top: 1px solid var(--line); margin: 14px 0" />
      </div>
      <div v-if="targets.length > 0" class="notice" data-test="cloud-consent">
        <p v-for="host in cloudHosts" :key="host" style="margin: 0 0 6px">
          聊天内容与人物档案将发送到 <strong>{{ host }}</strong>
        </p>
        <p v-if="targets.some((t) => t.provider_kind === 'embedding')" class="muted">
          向量化（Embedding）时，人物的经历文本也会发送到该地址。
        </p>
        <label class="row">
          <input v-model="cloudAgreed" type="checkbox" data-test="cloud-agreed" />
          <span style="margin: 0">我知道上述内容会发送到第三方服务，并同意。</span>
        </label>
      </div>
      <div class="row">
        <button class="ghost" @click="step = 1">上一步</button>
        <button :disabled="loading || (targets.length > 0 && !cloudAgreed)" @click="saveProviders">
          保存并继续
        </button>
      </div>
    </section>

    <section v-if="step === 3" class="card">
      <h2>年龄与用户协议</h2>
      <template v-if="app.isMinor">
        <div class="notice">
          你已声明为未成年人，已启用未成年人模式：不能创建亲属或伴侣类人物，关系只能选择朋友、老师、同学或虚构角色。
        </div>
        <div v-if="!downgradeOpen">
          <button class="small ghost" @click="downgradeOpen = true">我实际已年满 18 岁，修改声明</button>
        </div>
        <div v-else class="card" data-test="downgrade-panel">
          <p>
            改回成人需要二次确认，本次修改会被记录留痕。如果你确实未满 18 岁，请不要修改。
          </p>
          <label class="field row">
            <input v-model="downgradeConfirmed" type="checkbox" />
            <span style="margin: 0">我确认此前是误选，我已年满 18 岁。</span>
          </label>
          <div class="row">
            <button class="ghost small" @click="downgradeOpen = false">取消</button>
            <button class="small" :disabled="!downgradeConfirmed || loading" @click="confirmDowngrade">
              确认改为成人
            </button>
          </div>
        </div>
      </template>
      <template v-else>
        <label class="field row">
          <input v-model="declaration.age_group" type="radio" name="age" value="adult" />
          <span style="margin: 0">我已年满 18 岁</span>
        </label>
        <label class="field row">
          <input v-model="declaration.age_group" type="radio" name="age" value="minor" />
          <span style="margin: 0">我未满 18 岁</span>
        </label>
        <template v-if="declaration.age_group === 'minor'">
          <div class="notice">
            未成年人模式下不能创建亲属或伴侣类人物，关系只能选择朋友、老师、同学或虚构角色。
            声明为未成年人后不能直接改回成人。
          </div>
          <label class="field">
            <span>紧急联系人（必填，监护人或可信任的成年人的姓名与联系方式）</span>
            <input
              v-model="declaration.emergency_contact"
              type="text"
              data-test="emergency-contact"
              autocomplete="off"
            />
          </label>
        </template>
      </template>
      <label v-if="!app.isMinor" class="field row">
        <input v-model="declaration.agreed" type="checkbox" />
        <span style="margin: 0">
          我已阅读并同意：人物形象与回复均由 AI 生成；创建人物前我已取得被模拟者本人或有权人的授权；
          数据默认仅存本机，使用云端服务时相关内容会发送至第三方。
        </span>
      </label>
      <div class="row">
        <button class="ghost" @click="step = 2">上一步</button>
        <button
          :disabled="
            loading ||
            (!app.isMinor &&
              (!declaration.agreed ||
                (declaration.age_group === 'minor' && !declaration.emergency_contact.trim())))
          "
          @click="finish"
        >
          完成
        </button>
      </div>
    </section>

    <section v-if="step === 4" class="card">
      <h2>设置完成</h2>
      <p>现在可以创建第一个人物了。</p>
      <button @click="router.push('/')">开始使用</button>
    </section>

    <DataPanel v-if="app.isReady()" />
  </main>
</template>
