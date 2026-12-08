<template>
  <label
    class="lpr-switch"
    :class="{
      'lpr-switch--checked': modelValue,
      'lpr-switch--disabled': disabled,
      'lpr-switch--sm': size === 'sm',
    }"
    :style="{ '--lpr-sw-bg': activeColor }"
    @click.stop
  >
    <input
      type="checkbox"
      :checked="Boolean(modelValue)"
      :disabled="disabled"
      :aria-label="label || '切换开关'"
      @change="onChange"
    />
    <span class="lpr-switch__slider">
      <span class="lpr-switch__circle">
        <svg
          class="lpr-switch__cross"
          viewBox="0 0 16 16"
          aria-hidden="true"
        >
          <path
            d="M4.6 4.6a.9.9 0 0 1 1.27 0L8 6.73l2.13-2.13a.9.9 0 1 1 1.27 1.27L9.27 8l2.13 2.13a.9.9 0 0 1-1.27 1.27L8 9.27l-2.13 2.13a.9.9 0 0 1-1.27-1.27L6.73 8 4.6 5.87a.9.9 0 0 1 0-1.27z"
            fill="currentColor"
          />
        </svg>
        <svg
          class="lpr-switch__check"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <path
            d="M9.7 19.1a1 1 0 0 1-1.4 0l-5.6-5.6a1.5 1.5 0 0 1 0-2.1l.7-.7a1.5 1.5 0 0 1 2.1 0L9 14.2l9.5-9.5a1.5 1.5 0 0 1 2.1 0l.7.7a1.5 1.5 0 0 1 0 2.1z"
            fill="currentColor"
          />
        </svg>
      </span>
    </span>
  </label>
</template>

<script setup>
import { computed } from 'vue'

const TONE_MAP = {
  blue: '#3b82f6',
  cyan: '#0ea5e9',
  emerald: '#10b981',
  amber: '#f59e0b',
  violet: '#8b5cf6',
  rose: '#ef4444',
}

const props = defineProps({
  modelValue: {
    type: Boolean,
    default: false,
  },
  tone: {
    type: String,
    default: 'blue',
  },
  color: {
    type: String,
    default: '',
  },
  size: {
    type: String,
    default: 'md',
  },
  disabled: {
    type: Boolean,
    default: false,
  },
  label: {
    type: String,
    default: '',
  },
})

const emit = defineEmits(['update:modelValue', 'change'])

const activeColor = computed(() => props.color || TONE_MAP[props.tone] || '#3b82f6')

function onChange(event) {
  if (props.disabled) return
  const next = Boolean(event?.target?.checked)
  emit('update:modelValue', next)
  emit('change', next)
}
</script>

<style scoped>
.lpr-switch {
  --sw-w: 40px;
  --sw-h: 22px;
  --sw-dot: 16px;
  --sw-pad: 3px;
  --sw-travel: calc(var(--sw-w) - var(--sw-dot) - var(--sw-pad) * 2);
  --sw-ease: cubic-bezier(0.27, 0.2, 0.25, 1.51);
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  user-select: none;
  cursor: pointer;
}

.lpr-switch--sm {
  --sw-w: 36px;
  --sw-h: 20px;
  --sw-dot: 14px;
  --sw-pad: 3px;
}

.lpr-switch--disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.lpr-switch input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
  pointer-events: none;
}

.lpr-switch__slider {
  position: relative;
  box-sizing: border-box;
  width: var(--sw-w);
  height: var(--sw-h);
  border-radius: 999px;
  background: rgba(var(--v-theme-on-surface), 0.22);
  box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.16);
  display: inline-flex;
  align-items: center;
  transition: background 0.22s var(--sw-ease), box-shadow 0.22s ease;
}

.lpr-switch__slider::before {
  content: '';
  position: absolute;
  width: calc(var(--sw-dot) * 0.5);
  height: 3px;
  left: calc(var(--sw-pad) + var(--sw-dot) * 0.25);
  border-radius: 2px;
  background: rgba(255, 255, 255, 0.85);
  transform: translate3d(0, 0, 0);
  transition: transform 0.2s ease-in-out;
}

.lpr-switch__circle {
  position: absolute;
  left: var(--sw-pad);
  width: var(--sw-dot);
  height: var(--sw-dot);
  border-radius: 50%;
  background: #ffffff;
  box-shadow: 1px 1px 3px rgba(0, 0, 0, 0.24);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1;
  transform: translate3d(0, 0, 0);
  transition: transform 0.22s var(--sw-ease), box-shadow 0.22s ease;
}

.lpr-switch__cross,
.lpr-switch__check {
  position: absolute;
  transition: transform 0.22s var(--sw-ease), opacity 0.18s ease;
}

.lpr-switch__cross {
  width: 9px;
  height: 9px;
  color: rgba(71, 85, 105, 0.65);
  transform: scale(1);
  opacity: 1;
}

.lpr-switch__check {
  width: 10px;
  height: 10px;
  color: var(--lpr-sw-bg, #3b82f6);
  transform: scale(0);
  opacity: 0;
}

.lpr-switch--checked .lpr-switch__slider {
  background: var(--lpr-sw-bg, #3b82f6);
  box-shadow: 0 2px 10px color-mix(in srgb, var(--lpr-sw-bg, #3b82f6) 42%, transparent);
}

.lpr-switch--checked .lpr-switch__slider::before {
  transform: translate3d(var(--sw-travel), 0, 0);
}

.lpr-switch--checked .lpr-switch__circle {
  transform: translate3d(var(--sw-travel), 0, 0);
  box-shadow: -1px 1px 3px rgba(0, 0, 0, 0.22);
}

.lpr-switch--checked .lpr-switch__cross {
  transform: scale(0);
  opacity: 0;
}

.lpr-switch--checked .lpr-switch__check {
  transform: scale(1);
  opacity: 1;
}

.lpr-switch input:focus-visible + .lpr-switch__slider {
  outline: 2px solid var(--lpr-sw-bg, #3b82f6);
  outline-offset: 2px;
}
</style>
