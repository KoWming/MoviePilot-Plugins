<template>
  <div class="lpr-config">
    <!-- 顶栏 -->
    <div class="lpr-topbar">
      <div class="lpr-topbar__left">
        <div class="lpr-topbar__icon">
          <v-icon icon="mdi-cog-outline" size="24" />
        </div>
        <div class="min-w-0">
          <div class="lpr-topbar__title">本地插件仓库扩展 · 配置</div>
          <div class="lpr-topbar__sub">管理默认托管仓库目录、原生安装网关行为与调试快照策略</div>
        </div>
      </div>

      <div class="lpr-topbar__right">
        <v-btn-group variant="tonal" density="compact" class="elevation-0">
          <v-btn
            v-if="show_switch !== false"
            color="primary"
            size="small"
            min-width="40"
            class="px-0 px-sm-3"
            @click="emit('switch', 'page')"
          >
            <v-icon icon="mdi-view-dashboard-outline" size="18" class="mr-sm-1" />
            <span class="d-none d-sm-inline">工作台</span>
          </v-btn>
          <v-btn
            color="primary"
            size="small"
            min-width="40"
            class="px-0 px-sm-3"
            :loading="saving"
            @click="handleSave"
          >
            <v-icon icon="mdi-content-save-outline" size="18" class="mr-sm-1" />
            <span class="d-none d-sm-inline">保存</span>
          </v-btn>
          <v-btn
            color="primary"
            size="small"
            min-width="40"
            class="px-0 px-sm-3"
            @click="emit('close')"
          >
            <v-icon icon="mdi-close" size="18" class="mr-sm-1" />
            <span class="d-none d-sm-inline">关闭</span>
          </v-btn>
        </v-btn-group>
      </div>
    </div>

    <!-- 仅在无宿主环境的独立调试预览中作为回退提示 -->
    <v-snackbar
      v-model="fallbackSnackbar.show"
      :color="fallbackSnackbar.color"
      location="top right"
      timeout="3000"
      rounded="lg"
    >
      {{ fallbackSnackbar.text }}
    </v-snackbar>

    <div class="lpr-config-col">
      <!-- 卡片 1：核心行为开关 -->
      <div class="lpr-card">
        <div class="lpr-card__header">
          <span class="lpr-card__title d-flex align-center">
            <v-icon icon="mdi-toggle-switch-outline" size="18" color="#3b82f6" class="mr-1" />
            基础与安装策略
          </span>
        </div>

        <div class="lpr-switch-grid">
          <div
            class="lpr-switch-item"
            :class="{ 'lpr-switch-item--active': form.enabled }"
            style="--lpr-accent: 59, 130, 246"
            @click="form.enabled = !form.enabled"
          >
            <div class="lpr-switch-main">
              <div class="lpr-switch-icon">
                <v-icon icon="mdi-power-plug" size="18" />
              </div>
              <div class="min-w-0">
                <div class="lpr-switch-label">启用工作台</div>
                <div class="lpr-switch-desc">开放上传预检、多仓库管理与快照恢复</div>
              </div>
            </div>
            <UiSwitch v-model="form.enabled" tone="blue" label="启用工作台" />
          </div>

          <div
            class="lpr-switch-item"
            :class="{ 'lpr-switch-item--active': form.auto_install_after_upload }"
            style="--lpr-accent: 14, 165, 233"
            @click="form.auto_install_after_upload = !form.auto_install_after_upload"
          >
            <div class="lpr-switch-main">
              <div class="lpr-switch-icon">
                <v-icon icon="mdi-rocket-launch-outline" size="18" />
              </div>
              <div class="min-w-0">
                <div class="lpr-switch-label">入库后自动安装</div>
                <div class="lpr-switch-desc">提交入库后默认委托宿主网关安装</div>
              </div>
            </div>
            <UiSwitch
              v-model="form.auto_install_after_upload"
              tone="cyan"
              label="入库后自动安装"
            />
          </div>

          <div
            class="lpr-switch-item"
            :class="{ 'lpr-switch-item--active': form.auto_backup_before_install }"
            style="--lpr-accent: 139, 92, 246"
            @click="form.auto_backup_before_install = !form.auto_backup_before_install"
          >
            <div class="lpr-switch-main">
              <div class="lpr-switch-icon">
                <v-icon icon="mdi-shield-sync-outline" size="18" />
              </div>
              <div class="min-w-0">
                <div class="lpr-switch-label">覆盖前自动快照</div>
                <div class="lpr-switch-desc">升级、重装或回滚前自动备份旧版本</div>
              </div>
            </div>
            <UiSwitch
              v-model="form.auto_backup_before_install"
              tone="violet"
              label="覆盖前自动快照"
            />
          </div>
        </div>
      </div>

      <!-- 卡片 2：托管仓库与配额参数 -->
      <div class="lpr-card">
        <div class="lpr-card__header">
          <span class="lpr-card__title d-flex align-center">
            <v-icon icon="mdi-tune-variant" size="18" color="#0ea5e9" class="mr-1" />
            托管仓库与配额参数
          </span>
        </div>

        <div class="lpr-param-grid">
          <div class="lpr-param-card lpr-param-card--wide" style="--lpr-p-accent: 59, 130, 246">
            <div class="lpr-param-card__head">
              <v-icon icon="mdi-folder-pound-outline" size="17" color="#3b82f6" class="flex-shrink-0" />
              <span class="lpr-param-card__title" title="默认托管宿主高级设置中的本地插件仓库路径">
                默认托管宿主高级设置中的本地插件仓库路径
              </span>
            </div>
            <div class="d-flex align-center ga-2">
              <v-text-field
                v-model="form.default_repo_path"
                placeholder="留空自动读取宿主高级设置中的本地插件仓库路径（未设置时默认 /config/plugin-repo）"
                density="compact"
                variant="outlined"
                clearable
                hide-details
                class="lpr-input flex-grow-1"
              />
              <v-btn
                v-if="canSelectServerDirectory"
                size="small"
                class="lpr-qbtn lpr-qbtn--blue"
                height="38"
                @click="pickDefaultRepoDir"
              >
                <v-icon icon="mdi-folder-search-outline" size="15" class="mr-1" />
                浏览
              </v-btn>
            </div>
          </div>

          <div class="lpr-param-card" style="--lpr-p-accent: 245, 158, 11">
            <div class="lpr-param-card__head">
              <v-icon icon="mdi-history" size="17" color="#f59e0b" class="flex-shrink-0" />
              <span class="lpr-param-card__title">未星标快照保留</span>
              <span class="lpr-param-card__range">1-10 份</span>
            </div>
            <v-text-field
              v-model.number="form.backup_retention"
              type="number"
              min="1"
              max="10"
              density="compact"
              variant="outlined"
              hide-details
              class="lpr-input"
            />
          </div>

          <div class="lpr-param-card" style="--lpr-p-accent: 16, 185, 129">
            <div class="lpr-param-card__head">
              <v-icon icon="mdi-cloud-upload-outline" size="17" color="#10b981" class="flex-shrink-0" />
              <span class="lpr-param-card__title">单次上传上限</span>
              <span class="lpr-param-card__range">1-20 MB</span>
            </div>
            <v-text-field
              v-model.number="form.max_upload_mb"
              type="number"
              min="1"
              max="20"
              density="compact"
              variant="outlined"
              hide-details
              class="lpr-input"
            />
          </div>
        </div>

        <div class="lpr-field-hint">
          系统将在托管仓库内自动维护标准 V3 骨架（<code>package.v3.json</code> +
          <code>plugins.v3/&lt;插件ID小写&gt;/</code>）；点亮星标锁定的基线快照永久豁免容量淘汰。
        </div>
      </div>

      <!-- 卡片 3：原生协同机制说明 -->
      <div class="lpr-card">
        <div class="lpr-card__header">
          <span class="lpr-card__title d-flex align-center">
            <v-icon icon="mdi-compass-outline" size="18" color="#8b5cf6" class="mr-1" />
            原生本地仓库协同说明
          </span>
        </div>

        <div class="lpr-guide-grid">
          <div class="lpr-guide-item">
            <div class="lpr-guide-item__icon lpr-guide-item__icon--blue">
              <v-icon icon="mdi-shield-link-variant-outline" size="18" />
            </div>
            <div class="min-w-0">
              <div class="lpr-guide-item__title">原生安装流程</div>
              <div class="lpr-guide-item__desc">
                插件上传、导入与快照恢复均交由宿主原生本地仓库流程执行，完整保留事务回滚与异常自愈能力。
              </div>
            </div>
          </div>

          <div class="lpr-guide-item">
            <div class="lpr-guide-item__icon lpr-guide-item__icon--cyan">
              <v-icon icon="mdi-lightning-bolt-outline" size="18" />
            </div>
            <div class="min-w-0">
              <div class="lpr-guide-item__title">文件监控实时热重载</div>
              <div class="lpr-guide-item__desc">
                在宿主开启插件热重载开关后，已登记的本地仓库会自动接入目录监听，修改源码保存即自动生效。
              </div>
            </div>
          </div>

          <div class="lpr-guide-item">
            <div class="lpr-guide-item__icon lpr-guide-item__icon--violet">
              <v-icon icon="mdi-lock-check-outline" size="18" />
            </div>
            <div class="min-w-0">
              <div class="lpr-guide-item__title">环境变量锁定自适应</div>
              <div class="lpr-guide-item__desc">
                当容器通过环境变量固定了本地插件仓库路径时，会自动识别并选用已挂载的可写仓库目录安全运行。
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { getCurrentInstance, onMounted, reactive, ref, watch } from 'vue'
import UiSwitch from './UiSwitch.vue'
import { useHostBridge } from '../utils/hostBridge'

const props = defineProps({
  initialConfig: {
    type: Object,
    default: () => ({}),
  },
  api: {
    type: Object,
    default: null,
  },
  pluginId: {
    type: String,
    default: '',
  },
  sourcePluginId: {
    type: String,
    default: '',
  },
  hostSdk: {
    type: Object,
    default: null,
  },
  show_switch: {
    type: Boolean,
    default: true,
  },
})

const emit = defineEmits(['save', 'close', 'switch', 'layout'])
const instance = getCurrentInstance()

const {
  apiClient,
  canSelectServerDirectory,
  fallbackSnackbar,
  pluginEndpoint,
  notify,
  selectServerDirectory,
} = useHostBridge(props)

const saving = ref(false)

const form = reactive({
  enabled: true,
  default_repo_path: '',
  auto_backup_before_install: true,
  auto_install_after_upload: true,
  backup_retention: 5,
  max_upload_mb: 20,
})

function showBanner(text, type = 'success') {
  notify(type, text)
}

function applyForm(raw) {
  if (!raw || typeof raw !== 'object') return
  if (typeof raw.enabled === 'boolean') form.enabled = raw.enabled
  if (typeof raw.default_repo_path === 'string') form.default_repo_path = raw.default_repo_path
  if (typeof raw.auto_backup_before_install === 'boolean') {
    form.auto_backup_before_install = raw.auto_backup_before_install
  }
  if (typeof raw.auto_install_after_upload === 'boolean') {
    form.auto_install_after_upload = raw.auto_install_after_upload
  }
  const ret = Number(raw.backup_retention)
  if (Number.isFinite(ret) && ret >= 1) {
    form.backup_retention = Math.min(10, Math.round(ret))
  }
  const maxMb = Number(raw.max_upload_mb)
  if (Number.isFinite(maxMb) && maxMb >= 1) {
    form.max_upload_mb = Math.min(20, Math.round(maxMb))
  }
}

// 挂载前先同步回填宿主传入的 initialConfig，避免首帧开关状态闪烁跳动
if (props.initialConfig && Object.keys(props.initialConfig).length > 0) {
  applyForm(props.initialConfig)
}

watch(
  () => props.initialConfig,
  (val) => {
    if (val && Object.keys(val).length > 0) {
      applyForm(val)
    }
  },
  { deep: true }
)

async function loadRemoteConfig() {
  if (props.initialConfig && Object.keys(props.initialConfig).length > 0) {
    return
  }
  try {
    const res = await apiClient.value.get(pluginEndpoint('config'), { feedback: 'silent' })
    const payload = res?.data && typeof res.data === 'object' ? res.data : res
    applyForm(payload)
  } catch (err) {
    showBanner(`读取配置失败：${err?.message || err}`, 'error')
  }
}

async function pickDefaultRepoDir() {
  const picked = await selectServerDirectory(form.default_repo_path || '')
  if (picked) {
    form.default_repo_path = picked
  }
}

async function handleSave() {
  const retention = Math.min(10, Math.max(1, Math.round(Number(form.backup_retention) || 5)))
  const maxUpload = Math.min(20, Math.max(1, Math.round(Number(form.max_upload_mb) || 20)))
  form.backup_retention = retention
  form.max_upload_mb = maxUpload

  const payload = {
    enabled: Boolean(form.enabled),
    default_repo_path: String(form.default_repo_path || '').trim(),
    auto_backup_before_install: Boolean(form.auto_backup_before_install),
    auto_install_after_upload: Boolean(form.auto_install_after_upload),
    backup_retention: retention,
    max_upload_mb: maxUpload,
  }

  saving.value = true
  try {
    if (instance?.vnode?.props?.onSave) {
      emit('save', payload)
      return
    }
    const res = await apiClient.value.post(pluginEndpoint('config'), payload, {
      feedback: 'silent',
    })
    if (res?.success) {
      applyForm(res.data || payload)
      notify('success', res.message || '配置已保存')
    } else {
      notify('error', res?.message || '配置保存失败')
    }
  } catch (err) {
    showBanner(`保存失败：${err?.message || err}`, 'error')
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  emit('layout', { maxWidth: '58rem' })
  loadRemoteConfig()
})
</script>

<style scoped>
.lpr-config {
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 400px;
  font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Inter', sans-serif;
  color: rgba(var(--v-theme-on-surface), 0.85);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  border-radius: 8px;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.02), rgba(59, 130, 246, 0.03));
}

.lpr-config :deep(.v-btn) {
  transition: transform 0.16s ease, box-shadow 0.16s ease, background-color 0.16s ease,
    border-color 0.16s ease, opacity 0.16s ease;
}

.lpr-config :deep(.lpr-qbtn:not(.v-btn--disabled):hover) {
  transform: translateY(-1px);
}

.lpr-config :deep(.v-btn:not(.v-btn--disabled):active) {
  transform: scale(0.98);
}

.lpr-config .lpr-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 2px;
}

.lpr-config .lpr-topbar__left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex: 1;
}

.lpr-config .lpr-topbar__right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.lpr-config .lpr-topbar__right :deep(.v-btn-group) {
  flex-wrap: nowrap;
}

.lpr-config .lpr-topbar__icon {
  width: 42px;
  height: 42px;
  border-radius: 11px;
  background: rgba(59, 130, 246, 0.15);
  display: flex;
  align-items: center;
  justify-content: center;
  color: #3b82f6;
  flex-shrink: 0;
}

.lpr-config .lpr-topbar__title {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.3px;
  color: rgba(var(--v-theme-on-surface), 0.9);
}

.lpr-config .lpr-topbar__sub {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.55);
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lpr-config .lpr-config-col {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.lpr-config .lpr-card {
  background: rgba(var(--v-theme-on-surface), 0.03);
  border-radius: 14px;
  border: 0.5px solid rgba(var(--v-theme-on-surface), 0.08);
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.05);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.lpr-config .lpr-card__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.lpr-config .lpr-card__title {
  font-size: 13px;
  font-weight: 700;
  color: rgba(var(--v-theme-on-surface), 0.88);
}

/* 动态高光开关网格 */
.lpr-config .lpr-switch-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.lpr-config .lpr-switch-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.025);
  border: 0.5px solid rgba(var(--v-theme-on-surface), 0.07);
  cursor: pointer;
  transition: background 0.2s ease, border-color 0.2s ease, transform 0.2s ease;
}

.lpr-config .lpr-switch-item:hover {
  transform: translateY(-1px);
}

.lpr-config .lpr-switch-item--active {
  background: rgba(var(--lpr-accent, 59, 130, 246), 0.08);
  border-color: rgba(var(--lpr-accent, 59, 130, 246), 0.25);
}

.lpr-config .lpr-switch-main {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1;
}

.lpr-config .lpr-switch-icon {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  background: rgba(var(--v-theme-on-surface), 0.06);
  color: rgba(var(--v-theme-on-surface), 0.56);
  transition: background 0.2s ease, color 0.2s ease;
}

.lpr-config .lpr-switch-item--active .lpr-switch-icon {
  background: rgba(var(--lpr-accent, 59, 130, 246), 0.16);
  color: rgb(var(--lpr-accent, 59, 130, 246));
}

.lpr-config .lpr-switch-label {
  font-size: 13px;
  font-weight: 700;
  color: rgba(var(--v-theme-on-surface), 0.88);
}

.lpr-config .lpr-switch-desc {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.48);
  line-height: 1.35;
  margin-top: 2px;
}

/* 参数卡 */
.lpr-config .lpr-param-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.75fr) minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
}

.lpr-config .lpr-param-card {
  min-width: 0;
  padding: 10px 12px 9px;
  border-radius: 12px;
  border: 0.5px solid rgba(var(--v-theme-on-surface), 0.08);
  background: rgba(var(--v-theme-on-surface), 0.025);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
  transition: transform 0.2s ease, border-color 0.2s ease, background 0.2s ease;
}

.lpr-config .lpr-param-card:hover {
  transform: translateY(-1px);
  border-color: rgba(var(--lpr-p-accent, 59, 130, 246), 0.28);
  background: rgba(var(--lpr-p-accent, 59, 130, 246), 0.04);
}

.lpr-config .lpr-param-card__head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 7px;
  font-size: 12px;
  font-weight: 700;
  color: rgba(var(--v-theme-on-surface), 0.76);
  white-space: nowrap;
}

.lpr-config .lpr-param-card__title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lpr-config .lpr-param-card__range {
  flex-shrink: 0;
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: rgba(var(--v-theme-on-surface), 0.07);
  color: rgba(var(--v-theme-on-surface), 0.54);
  white-space: nowrap;
}

.lpr-config .lpr-input :deep(.v-field) {
  border-radius: 11px;
  background: rgba(var(--v-theme-surface), 0.48);
  font-size: 12.5px;
}

.lpr-config .lpr-qbtn {
  border-radius: 6px !important;
  font-weight: 600 !important;
  font-size: 12px !important;
  letter-spacing: 0 !important;
  text-transform: none !important;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.1) !important;
}

.lpr-config .lpr-qbtn--blue {
  background: rgba(59, 130, 246, 0.18) !important;
  color: #3b82f6 !important;
  border: 1px solid rgba(59, 130, 246, 0.36) !important;
}

.lpr-config .lpr-qbtn--blue:not(.v-btn--disabled):hover {
  background: rgba(59, 130, 246, 0.26) !important;
  box-shadow: 0 6px 16px rgba(59, 130, 246, 0.2) !important;
}

.lpr-config .lpr-field-hint {
  font-size: 11px;
  line-height: 1.5;
  color: rgba(var(--v-theme-on-surface), 0.5);
  margin-top: -4px;
}

/* 说明网格 */
.lpr-config .lpr-guide-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.lpr-config .lpr-guide-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 11px;
  background: rgba(var(--v-theme-surface), 0.84);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.07);
}

.lpr-config .lpr-guide-item__icon {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.lpr-config .lpr-guide-item__icon--blue {
  background: rgba(59, 130, 246, 0.14);
  color: #3b82f6;
}

.lpr-config .lpr-guide-item__icon--cyan {
  background: rgba(14, 165, 233, 0.14);
  color: #0ea5e9;
}

.lpr-config .lpr-guide-item__icon--violet {
  background: rgba(139, 92, 246, 0.14);
  color: #8b5cf6;
}

.lpr-config .lpr-guide-item__title {
  font-size: 12px;
  font-weight: 800;
  color: rgba(var(--v-theme-on-surface), 0.86);
}

.lpr-config .lpr-guide-item__desc {
  font-size: 11px;
  line-height: 1.48;
  color: rgba(var(--v-theme-on-surface), 0.56);
  margin-top: 2px;
}

@media (max-width: 960px) {
  .lpr-config .lpr-switch-grid,
  .lpr-config .lpr-guide-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .lpr-config .lpr-param-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .lpr-config .lpr-param-card--wide {
    grid-column: 1 / -1;
  }
}

@media (max-width: 600px) {
  .lpr-config {
    padding: 14px;
  }

  .lpr-config .lpr-topbar {
    align-items: flex-start;
    gap: 10px;
  }

  .lpr-config .lpr-topbar__right :deep(.v-btn) {
    min-width: 36px !important;
    padding-inline: 0 !important;
  }

  .lpr-config .lpr-switch-grid,
  .lpr-config .lpr-param-grid,
  .lpr-config .lpr-guide-grid {
    grid-template-columns: 1fr;
  }

  .lpr-config .lpr-param-card--wide {
    grid-column: span 1;
  }
}
</style>
