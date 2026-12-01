<script setup lang="ts">
import { ref } from 'vue'
import { ApiError, type FeedbackTarget } from '@/api'
import { useChatStore, type ChatItem } from '@/stores/chat'

const props = defineProps<{ item: ChatItem }>()
const chat = useChatStore()

const open = ref<'not_like_him' | 'wrong_fact' | null>(null)
const target = ref<FeedbackTarget | null>(null)
const text = ref('')
const done = ref('')
const error = ref('')
const busy = ref(false)

const TARGETS: { value: FeedbackTarget; label: string; hint: string }[] = [
  { value: 'persona_event', label: '纠正人物的经历', hint: '人物说错了他自己的往事' },
  { value: 'user_fact', label: '纠正关于我的事实', hint: '人物记错了关于我的信息' },
]

function toggle(kind: 'not_like_him' | 'wrong_fact') {
  open.value = open.value === kind ? null : kind
  target.value = null
  text.value = ''
  error.value = ''
}

async function submit() {
  if (!open.value) return
  // “记错了”必须明确纠正对象，不让后端去猜
  if (open.value === 'wrong_fact' && !target.value) {
    error.value = '请先选择要纠正的是人物的经历，还是关于你的事实。'
    return
  }
  busy.value = true
  error.value = ''
  const value = text.value.trim() || undefined
  try {
    if (open.value === 'wrong_fact' && target.value) {
      await chat.feedback(props.item.id, {
        kind: 'wrong_fact',
        target: target.value,
        correct_text: value,
      })
      done.value =
        target.value === 'persona_event' && value
          ? '已记录。纠正内容生成了一条“待确认”的经历，请到人物档案的时间线确认后才会生效。'
          : '已标记为记错了。'
    } else {
      await chat.feedback(props.item.id, { kind: 'not_like_him', note: value })
      done.value = '已记录，之后会避免这样说。'
    }
    open.value = null
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '提交失败，请稍后重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div>
    <div class="row" style="margin-top: 4px">
      <button class="small ghost" @click="toggle('not_like_him')">他不会这样说</button>
      <button class="small ghost" @click="toggle('wrong_fact')">记错了</button>
      <span v-if="done" class="muted ok">{{ done }}</span>
    </div>
    <div v-if="open" class="card" style="margin-top: 6px; padding: 10px">
      <div v-if="open === 'wrong_fact'" class="field" role="radiogroup" aria-label="纠正对象">
        <label v-for="t in TARGETS" :key="t.value" class="row" style="margin-bottom: 4px">
          <input v-model="target" type="radio" name="feedback-target" :value="t.value" />
          <span style="margin: 0">
            {{ t.label }}<span class="muted">（{{ t.hint }}）</span>
          </span>
        </label>
      </div>
      <label class="field" style="margin-bottom: 6px">
        <span>
          {{ open === 'wrong_fact' ? '正确的说法是什么？（可留空）' : '他平时会怎么说？（可留空）' }}
        </span>
        <input v-model="text" type="text" @keyup.enter="submit" />
      </label>
      <div v-if="error" class="error">{{ error }}</div>
      <div class="row">
        <button
          class="small"
          :disabled="busy || (open === 'wrong_fact' && !target)"
          @click="submit"
        >
          提交
        </button>
        <button class="small ghost" @click="open = null">取消</button>
      </div>
    </div>
  </div>
</template>
