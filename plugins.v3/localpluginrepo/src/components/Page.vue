<template>
  <div class="lpr-page">
    <!-- 顶栏 -->
    <div class="lpr-topbar">
      <div class="lpr-topbar__left">
        <div class="lpr-topbar__icon">
          <v-icon icon="mdi-package-variant-closed-plus" size="24" />
        </div>
        <div class="min-w-0">
          <div class="d-flex align-center flex-wrap ga-2">
            <span class="lpr-topbar__title">本地插件仓库扩展</span>
            <span
              class="lpr-status-pill"
              :class="
                overview.auto_reload_active ? 'lpr-status-pill--emerald' : 'lpr-status-pill--muted'
              "
            >
              <v-icon
                :icon="
                  overview.auto_reload_active
                    ? 'mdi-lightning-bolt'
                    : 'mdi-lightning-bolt-outline'
                "
                size="12"
                class="mr-1"
              />
              {{ overview.auto_reload_active ? '热重载监控中' : '手动热重载' }}
            </span>
            <span
              v-if="overview.env_locked"
              class="lpr-status-pill lpr-status-pill--amber"
              :title="overview.env_lock_hint"
            >
              <v-icon icon="mdi-lock-outline" size="12" class="mr-1" />
              环境变量锁定
            </span>
          </div>
          <div class="lpr-topbar__sub">
            原生本地仓库扩展 · 上传预检入库 · 多仓管理 · 元数据编辑 · 星标快照恢复
          </div>
        </div>
      </div>

      <div class="lpr-topbar__right">
        <v-btn-group variant="tonal" density="compact" class="elevation-0">
          <v-btn
            color="primary"
            size="small"
            min-width="40"
            class="px-0 px-sm-3"
            :loading="refreshing"
            @click="refreshAll(true)"
          >
            <v-icon icon="mdi-refresh" size="18" class="mr-sm-1" />
            <span class="d-none d-sm-inline">刷新</span>
          </v-btn>
          <v-btn
            v-if="show_switch !== false"
            color="primary"
            size="small"
            min-width="40"
            class="px-0 px-sm-3"
            @click="emit('switch', 'config')"
          >
            <v-icon icon="mdi-cog" size="18" class="mr-sm-1" />
            <span class="d-none d-sm-inline">配置</span>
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

    <!-- 首次加载微光骨架屏 -->
    <div v-if="initialLoading" class="lpr-skeleton">
      <div class="lpr-stat-grid">
        <div v-for="i in 4" :key="'sk-s-' + i" class="lpr-stat-card lpr-sk-stat">
          <div class="lpr-sk lpr-sk-icon"></div>
          <div class="flex-grow-1">
            <div class="lpr-sk lpr-sk-line lpr-sk-line--short"></div>
            <div class="lpr-sk lpr-sk-line"></div>
          </div>
        </div>
      </div>
      <div class="lpr-hero-row">
        <div class="lpr-card">
          <div class="lpr-card-title lpr-card-title--blue">
            <div class="lpr-sk lpr-sk-title"></div>
          </div>
          <div class="lpr-card-body">
            <div class="lpr-sk" style="height: 150px; border-radius: 12px"></div>
          </div>
        </div>
        <div class="lpr-card">
          <div class="lpr-card-title lpr-card-title--violet">
            <div class="lpr-sk lpr-sk-title"></div>
          </div>
          <div class="lpr-card-body d-flex flex-column ga-2">
            <div v-for="i in 3" :key="'sk-w-' + i" class="lpr-sk" style="height: 52px"></div>
          </div>
        </div>
      </div>
    </div>

    <!-- 主内容区 -->
    <div v-else class="lpr-content">
      <div v-if="!overview.enabled" class="lpr-dashed-tip lpr-dashed-tip--amber">
        <v-icon icon="mdi-alert-circle-outline" size="15" class="mr-1" />
        插件当前处于停用状态，上传入库功能已暂停；请点击右上角「配置」开启工作台开关。
      </div>

      <!-- 四维染色玻璃统计卡 -->
      <div class="lpr-stat-grid">
        <div class="lpr-stat-card lpr-stat--blue" @click="repoManagerDialog = true">
          <div class="lpr-stat-icon">
            <v-icon icon="mdi-folder-multiple-outline" size="20" />
          </div>
          <div class="min-w-0">
            <div class="lpr-stat-title">托管本地仓库</div>
            <div class="lpr-stat-value">{{ overview.repo_count }}</div>
          </div>
        </div>

        <div class="lpr-stat-card lpr-stat--emerald" @click="focusPackagesFilter('all')">
          <div class="lpr-stat-icon">
            <v-icon icon="mdi-puzzle-outline" size="20" />
          </div>
          <div class="min-w-0">
            <div class="lpr-stat-title">本地仓库插件</div>
            <div class="lpr-stat-value">{{ overview.total_packages }}</div>
          </div>
        </div>

        <div class="lpr-stat-card lpr-stat--amber" @click="focusPackagesFilter('modified')">
          <div class="lpr-stat-icon">
            <v-icon icon="mdi-sync-alert" size="20" />
          </div>
          <div class="min-w-0">
            <div class="lpr-stat-title">有改动待同步</div>
            <div class="lpr-stat-value">{{ overview.unsynced_count }}</div>
          </div>
        </div>

        <div class="lpr-stat-card lpr-stat--violet" @click="scrollToBackups('')">
          <div class="lpr-stat-icon">
            <v-icon icon="mdi-history" size="20" />
          </div>
          <div class="min-w-0">
            <div class="lpr-stat-title">独立调试快照</div>
            <div class="lpr-stat-value">{{ overview.backup_count }}</div>
          </div>
        </div>
      </div>

      <!-- 顶部等高双栏：外框等高对齐，右栏固定紧凑间距不因左栏展开而拉伸变形 -->
      <div class="lpr-hero-row">
        <!-- 左卡：上传与 AST 预检入库 -->
        <div class="lpr-card lpr-upload-card">
          <div class="lpr-card-title lpr-card-title--blue">
            <div class="d-flex align-center min-w-0">
              <v-icon icon="mdi-cloud-upload-outline" size="18" color="#3b82f6" class="mr-2" />
              <span>上传入库</span>
              <span class="lpr-card-sub">零执行 AST 预检</span>
            </div>
            <v-spacer />
            <span class="lpr-head-pill lpr-head-pill--blue">
              ≤ {{ overview.config?.max_upload_mb || 20 }} MB
            </span>
          </div>

          <div class="lpr-card-body">
            <input
              ref="hiddenFileInput"
              type="file"
              accept=".zip,.py,application/zip,text/x-python"
              style="display: none"
              @change="handleFileInputChange"
            />
            <!-- 目标仓库选择 -->
            <div class="lpr-target-bar mb-3">
              <span class="lpr-target-bar__label">
                <v-icon icon="mdi-folder-pound-outline" size="15" color="#3b82f6" class="mr-1" />
                目标仓库
              </span>
              <v-select
                v-model="uploadTargetRepo"
                :items="writableRepoSelectItems"
                item-title="title"
                item-value="value"
                density="compact"
                variant="outlined"
                hide-details
                class="lpr-input flex-grow-1"
              />
            </div>

            <!-- 未上传：毛玻璃拖拽区 -->
            <div v-if="!inspectData" class="lpr-upload-stage">
              <div
                class="lpr-dropzone"
                :class="{
                  'lpr-dropzone--over': dragOver,
                  'lpr-dropzone--busy': inspecting,
                }"
                @dragover.prevent="dragOver = true"
                @dragleave.prevent="dragOver = false"
                @drop.prevent="handleDropFile"
                @click="triggerHiddenFileInput"
              >
                <v-progress-circular
                  v-if="inspecting"
                  indeterminate
                  color="primary"
                  size="30"
                  width="3"
                  class="mb-2"
                />
                <div v-else class="lpr-dropzone__icon">
                  <v-icon icon="mdi-folder-zip-outline" size="26" />
                </div>
                <div class="lpr-dropzone__title">
                  {{
                    inspecting
                      ? '正在沙箱安全解压并解析 AST 元数据...'
                      : '点击选择或将 .zip 归档包 / .py 单文件插件拖拽至此处'
                  }}
                </div>
                <div class="lpr-dropzone__hint">
                  自动识别平铺、单目录包裹、<code>plugins.v3/</code> 仓库切片与单文件插件
                </div>
              </div>

              <!-- 最近一次入库回执 -->
              <div
                v-if="lastCommitResult"
                class="lpr-receipt mt-3"
                :class="{ 'lpr-receipt--warn': lastCommitResult.restart_required }"
              >
                <div class="d-flex align-center justify-space-between ga-2">
                  <div class="d-flex align-center ga-2 min-w-0">
                    <v-icon icon="mdi-check-circle" size="16" color="#10b981" />
                    <span class="font-weight-bold text-truncate">
                      {{ lastCommitResult.plugin_name }} v{{ lastCommitResult.version }}
                      {{
                        lastCommitResult.installed_via_host
                          ? '已入库并经宿主网关安装'
                          : '已写入本地仓库'
                      }}
                    </span>
                  </div>
                  <button type="button" class="lpr-inline-x" @click="lastCommitResult = null">
                    <v-icon icon="mdi-close" size="14" />
                  </button>
                </div>
                <div class="lpr-receipt__sub">
                  <code>{{ lastCommitResult.repo_url }}</code>
                  <span v-if="lastCommitResult.backup_created">
                    · 已留存旧版快照 v{{ lastCommitResult.backup_created.version }}
                  </span>
                </div>
                <div v-if="lastCommitResult.restart_required" class="lpr-receipt__warn">
                  检测到原生 C 扩展变更，建议重启 MoviePilot 进程以完全激活新依赖。
                </div>
              </div>
            </div>

            <!-- 已预检：AST 静态预检通行证 -->
            <div v-else class="lpr-passport">
              <div class="lpr-passport__head">
                <div class="lpr-avatar">
                  <img
                    v-if="isHttpIcon(inspectData.meta.plugin_icon)"
                    :src="inspectData.meta.plugin_icon"
                    alt="icon"
                    @error="onImgFallback"
                  />
                  <v-icon v-else icon="mdi-puzzle-outline" size="22" color="#3b82f6" />
                </div>
                <div class="min-w-0 flex-grow-1">
                  <div class="d-flex align-center flex-wrap ga-1">
                    <span class="lpr-passport__name">{{ inspectData.meta.plugin_name }}</span>
                    <span class="lpr-badge lpr-badge--blue">
                      v{{ inspectData.meta.plugin_version }}
                    </span>
                    <span
                      class="lpr-badge"
                      :class="`lpr-badge--${actionKindMeta(inspectData.action_kind).tone}`"
                    >
                      {{ actionKindMeta(inspectData.action_kind).label }}
                    </span>
                    <span
                      v-if="inspectData.meta.is_vue_federation"
                      class="lpr-badge lpr-badge--cyan"
                    >
                      Vue 联邦
                    </span>
                    <span
                      v-if="
                        inspectData.meta.is_vue_federation &&
                        inspectData.meta.has_frontend_bundle === false
                      "
                      class="lpr-badge lpr-badge--rose"
                    >
                      缺少前端产物
                    </span>
                  </div>
                  <div class="lpr-passport__meta">
                    <code>{{ inspectData.meta.plugin_id }}</code> ·
                    {{ inspectData.meta.upload_format === 'py' ? '单文件 .py' : 'ZIP 归档' }} ·
                    {{ inspectData.meta.file_count }} 文件 ({{
                      formatBytes(inspectData.meta.total_bytes)
                    }})
                  </div>
                </div>
              </div>

              <div class="lpr-passport__stats">
                <div class="lpr-pstat">
                  <span>现有版本对比</span>
                  <b>
                    仓 {{ inspectData.repo_existing_version ? `v${inspectData.repo_existing_version}` : '无' }}
                    / 运行 {{ inspectData.runtime_installed ? `v${inspectData.runtime_version || '?'}` : '未装' }}
                  </b>
                </div>
                <div class="lpr-pstat">
                  <span>宿主兼容准入</span>
                  <b :class="inspectData.compatible ? 'lpr-c-emerald' : 'lpr-c-rose'">
                    {{ inspectData.compatible ? '兼容当前运行时' : '环境不兼容' }}
                  </b>
                </div>
                <div
                  class="lpr-pstat"
                  :title="formatDependencyTooltip(inspectData.meta)"
                >
                  <span>
                    {{
                      inspectData.meta.dependency_manifest
                        ? `Python 依赖 (${inspectData.meta.dependency_manifest})`
                        : '声明 Python 依赖'
                    }}
                  </span>
                  <b>
                    {{ formatDependencySummary(inspectData.meta) }}
                  </b>
                </div>
              </div>

              <div
                v-if="inspectData.meta.dependencies && inspectData.meta.dependencies.length"
                class="lpr-dep-chips mt-2"
              >
                <span
                  v-for="dep in inspectData.meta.dependencies.slice(0, 6)"
                  :key="dep"
                  class="lpr-badge lpr-badge--cyan"
                >
                  {{ dep }}
                </span>
                <span
                  v-if="inspectData.meta.dependencies.length > 6"
                  class="lpr-badge lpr-badge--muted"
                >
                  +{{ inspectData.meta.dependencies.length - 6 }} 项
                </span>
              </div>

              <div
                v-if="inspectData.can_commit === false && inspectData.block_reason"
                class="lpr-dashed-tip lpr-dashed-tip--rose mt-2"
              >
                <v-icon icon="mdi-alert-octagon-outline" size="16" class="mr-2 flex-shrink-0" />
                <span>{{ inspectData.block_reason }}</span>
              </div>
              <div
                v-for="(warn, wIdx) in inspectData.warnings"
                :key="wIdx"
                class="lpr-dashed-tip lpr-dashed-tip--amber mt-2"
              >
                {{ warn }}
              </div>
              <div
                v-if="!inspectData.compatible && inspectData.compatibility_message"
                class="lpr-dashed-tip lpr-dashed-tip--rose mt-2"
              >
                {{ inspectData.compatibility_message }}
              </div>

              <!-- 动态高光微动效开关行 -->
              <div class="lpr-switch-pair mt-3">
                <div
                  class="lpr-mini-switch"
                  :class="{
                    'lpr-mini-switch--active':
                      commitForm.backup_before && inspectData.can_commit !== false,
                    'lpr-mini-switch--disabled': inspectData.can_commit === false,
                  }"
                  style="--lpr-accent: 245, 158, 11"
                  @click="
                    inspectData.can_commit !== false &&
                      (commitForm.backup_before = !commitForm.backup_before)
                  "
                >
                  <span>覆盖前自动备份快照</span>
                  <UiSwitch
                    v-model="commitForm.backup_before"
                    tone="amber"
                    size="sm"
                    :disabled="inspectData.can_commit === false"
                    label="覆盖前自动备份快照"
                  />
                </div>

                <div
                  class="lpr-mini-switch"
                  :class="{
                    'lpr-mini-switch--active':
                      commitForm.install_now && inspectData.can_commit !== false,
                    'lpr-mini-switch--disabled':
                      !inspectData.compatible || inspectData.can_commit === false,
                  }"
                  style="--lpr-accent: 16, 185, 129"
                  @click="
                    inspectData.compatible &&
                      inspectData.can_commit !== false &&
                      (commitForm.install_now = !commitForm.install_now)
                  "
                >
                  <span>入库后经宿主网关安装</span>
                  <UiSwitch
                    v-model="commitForm.install_now"
                    tone="emerald"
                    size="sm"
                    :disabled="!inspectData.compatible || inspectData.can_commit === false"
                    label="入库后经宿主网关安装"
                  />
                </div>
              </div>

              <div
                class="lpr-note-collapse"
                :class="{
                  'lpr-note-collapse--open':
                    commitForm.backup_before && inspectData.can_commit !== false,
                }"
                :aria-hidden="!(commitForm.backup_before && inspectData.can_commit !== false)"
              >
                <div class="lpr-note-collapse__inner">
                  <div class="lpr-note-collapse__spacer">
                    <v-text-field
                      v-model="commitForm.backup_note"
                      placeholder="快照备注（选填，例如：升级前稳定基线）"
                      prepend-inner-icon="mdi-tag-text-outline"
                      density="compact"
                      variant="outlined"
                      hide-details
                      class="lpr-input"
                    />
                  </div>
                </div>
              </div>

              <div class="lpr-modal-actions mt-3">
                <v-btn
                  variant="flat"
                  class="lpr-btn-cancel mr-auto"
                  :disabled="committing || inspecting"
                  :loading="inspecting"
                  @click="triggerHiddenFileInput"
                >
                  <v-icon icon="mdi-file-replace-outline" size="15" class="mr-1" />
                  重选文件
                </v-btn>
                <v-btn
                  variant="flat"
                  class="lpr-btn-cancel"
                  :disabled="committing"
                  @click="resetInspectState"
                >
                  取消
                </v-btn>
                <v-btn
                  variant="flat"
                  class="lpr-btn-cta lpr-btn-cta--blue"
                  :disabled="committing || inspectData.can_commit === false"
                  :loading="committing"
                  @click="submitCommitUpload"
                >
                  <v-icon
                    :icon="
                      inspectData.can_commit === false
                        ? 'mdi-block-helper'
                        : commitForm.install_now
                        ? 'mdi-rocket-launch-outline'
                        : 'mdi-database-arrow-down-outline'
                    "
                    size="15"
                    class="mr-1"
                  />
                  {{
                    inspectData.can_commit === false
                      ? '缺少前端产物'
                      : commitForm.install_now
                      ? '确认入库并安装'
                      : '仅写入本地仓库'
                  }}
                </v-btn>
              </div>
            </div>
          </div>
        </div>

        <!-- 右卡：快捷工作流（固定间距垂直栈，完全独立于左栏高度） -->
        <div class="lpr-card lpr-workflow-card">
          <div class="lpr-card-title lpr-card-title--violet">
            <div class="d-flex align-center">
              <v-icon icon="mdi-lightning-bolt-outline" size="18" color="#8b5cf6" class="mr-2" />
              <span>快捷工作流</span>
              <span class="lpr-card-sub">仓库挂载、导入与快照</span>
            </div>
          </div>

          <div class="lpr-card-body lpr-workflow-stack">
            <div class="lpr-action-card" @click="repoManagerDialog = true">
              <div class="lpr-action-card__icon lpr-action-card__icon--blue">
                <v-icon icon="mdi-folder-network-outline" size="18" />
              </div>
              <div class="lpr-action-card__main">
                <div class="lpr-action-card__label">多本地仓库目录管理</div>
                <div class="lpr-action-card__desc">
                  维护本地插件仓库登记、初始化与优先级排序
                </div>
              </div>
              <v-btn
                size="small"
                class="lpr-qbtn lpr-qbtn--blue"
                @click.stop="repoManagerDialog = true"
              >
                管理目录
              </v-btn>
            </div>

            <div
              class="lpr-action-card"
              @click="openRepoIndexModal(uploadTargetRepo || overview.default_repo_path)"
            >
              <div class="lpr-action-card__icon lpr-action-card__icon--cyan">
                <v-icon icon="mdi-code-json" size="18" />
              </div>
              <div class="lpr-action-card__main">
                <div class="lpr-action-card__label">编辑 package.v3.json 索引</div>
                <div class="lpr-action-card__desc">
                  全量源码编辑、孤立条目排查与 AST 一键补全
                </div>
              </div>
              <v-btn
                size="small"
                class="lpr-qbtn lpr-qbtn--cyan"
                @click.stop="openRepoIndexModal(uploadTargetRepo || overview.default_repo_path)"
              >
                编辑索引
              </v-btn>
            </div>

            <div class="lpr-action-card" @click="openImportInstalledDialog">
              <div class="lpr-action-card__icon lpr-action-card__icon--violet">
                <v-icon icon="mdi-application-import" size="18" />
              </div>
              <div class="lpr-action-card__main">
                <div class="lpr-action-card__label">导入宿主已安装插件</div>
                <div class="lpr-action-card__desc">
                  复制在线插件源码入库并转为本地开发态
                </div>
              </div>
              <v-btn
                size="small"
                class="lpr-qbtn lpr-qbtn--violet"
                @click.stop="openImportInstalledDialog"
              >
                选择导入
              </v-btn>
            </div>

            <div class="lpr-action-card" @click="openQuickSnapshotModal('', 'auto', '')">
              <div class="lpr-action-card__icon lpr-action-card__icon--amber">
                <v-icon icon="mdi-camera-outline" size="18" />
              </div>
              <div class="lpr-action-card__main">
                <div class="lpr-action-card__label">手动创建调试快照</div>
                <div class="lpr-action-card__desc">
                  随时抓取仓库或运行态快照并支持星标锁定
                </div>
              </div>
              <v-btn
                size="small"
                class="lpr-qbtn lpr-qbtn--amber"
                @click.stop="openQuickSnapshotModal('', 'auto', '')"
              >
                创建快照
              </v-btn>
            </div>

            <div class="lpr-repo-bar" :title="overview.default_repo_path">
              <v-icon icon="mdi-folder-check-outline" size="15" color="#10b981" class="mr-2 flex-shrink-0" />
              <span class="text-truncate">
                默认仓库：<code>{{ overview.default_repo_path || '初始化中...' }}</code>
              </span>
            </div>
          </div>
        </div>
      </div>

      <!-- 主卡片：本地仓库插件清单 -->
      <div class="lpr-card">
        <div class="lpr-card-title lpr-card-title--emerald lpr-card-title--wrap">
          <div class="d-flex align-center ga-2">
            <span class="d-flex align-center">
              <v-icon icon="mdi-package-variant" size="18" color="#10b981" class="mr-2" />
              本地仓库插件
            </span>
            <span class="lpr-badge lpr-badge--emerald">{{ filteredPackages.length }}</span>
          </div>

          <div class="d-flex align-center flex-wrap ga-2">
            <!-- 仓库筛选下拉 -->
            <v-menu location="bottom end" :offset="6">
              <template #activator="{ props: repoMenuProps }">
                <button
                  v-bind="repoMenuProps"
                  type="button"
                  class="lpr-drop-trigger"
                  :class="{ 'lpr-drop-trigger--active': selectedRepoPath !== '' }"
                  :title="selectedRepoPath || '全部本地插件仓库'"
                >
                  <v-icon
                    :icon="selectedRepoPath ? 'mdi-folder-check-outline' : 'mdi-folder-multiple-outline'"
                    size="14"
                  />
                  <span class="lpr-drop-trigger__text">{{ activeRepoFilterLabel }}</span>
                  <v-icon icon="mdi-chevron-down" size="14" class="lpr-drop-trigger__arrow" />
                </button>
              </template>
              <div class="lpr-menu lpr-menu--filter">
                <button
                  type="button"
                  class="lpr-menu__item"
                  :class="{ 'lpr-menu__item--active': selectedRepoPath === '' }"
                  @click="selectedRepoPath = ''"
                >
                  <span class="lpr-menu__icon lpr-menu__icon--emerald">
                    <v-icon icon="mdi-folder-multiple-outline" size="14" />
                  </span>
                  <span class="lpr-menu__label">全部仓库</span>
                  <span class="lpr-menu__count">{{ packages.length }}</span>
                  <v-icon
                    v-if="selectedRepoPath === ''"
                    icon="mdi-check"
                    size="14"
                    color="#10b981"
                  />
                </button>
                <div v-if="repos.length > 0" class="lpr-menu__divider" />
                <button
                  v-for="repo in repos"
                  :key="repo.repo_id"
                  type="button"
                  class="lpr-menu__item"
                  :class="{ 'lpr-menu__item--active': selectedRepoPath === repo.path }"
                  :title="repo.path"
                  @click="selectedRepoPath = repo.path"
                >
                  <span
                    class="lpr-menu__icon"
                    :class="repo.is_default_managed ? 'lpr-menu__icon--amber' : 'lpr-menu__icon--blue'"
                  >
                    <v-icon
                      :icon="repo.is_default_managed ? 'mdi-star' : 'mdi-folder-outline'"
                      size="14"
                    />
                  </span>
                  <span class="lpr-menu__label">{{ shortRepoName(repo.path) }}</span>
                  <span class="lpr-menu__count">{{ repo.package_count }}</span>
                  <v-icon
                    v-if="selectedRepoPath === repo.path"
                    icon="mdi-check"
                    size="14"
                    color="#10b981"
                  />
                </button>
              </div>
            </v-menu>

            <!-- 状态筛选下拉 -->
            <v-menu location="bottom end" :offset="6">
              <template #activator="{ props: statusMenuProps }">
                <button
                  v-bind="statusMenuProps"
                  type="button"
                  class="lpr-drop-trigger"
                  :class="{ 'lpr-drop-trigger--active': pkgSyncFilter !== 'all' }"
                >
                  <span
                    class="lpr-status-dot"
                    :class="`lpr-status-dot--${activeSyncFilterOption.tone}`"
                  />
                  <span class="lpr-drop-trigger__text">
                    {{ activeSyncFilterOption.label }} ({{ activeSyncFilterOption.count }})
                  </span>
                  <v-icon icon="mdi-chevron-down" size="14" class="lpr-drop-trigger__arrow" />
                </button>
              </template>
              <div class="lpr-menu lpr-menu--filter">
                <button
                  v-for="opt in syncFilterOptions"
                  :key="opt.value"
                  type="button"
                  class="lpr-menu__item"
                  :class="{ 'lpr-menu__item--active': pkgSyncFilter === opt.value }"
                  @click="pkgSyncFilter = opt.value"
                >
                  <span
                    class="lpr-status-dot lpr-status-dot--lg"
                    :class="`lpr-status-dot--${opt.tone}`"
                  />
                  <span class="lpr-menu__label">{{ opt.label }}</span>
                  <span class="lpr-menu__count">{{ opt.count }}</span>
                  <v-icon
                    v-if="pkgSyncFilter === opt.value"
                    icon="mdi-check"
                    size="14"
                    color="#10b981"
                  />
                </button>
              </div>
            </v-menu>

            <v-text-field
              v-model="pkgSearch"
              placeholder="搜索插件..."
              prepend-inner-icon="mdi-magnify"
              density="compact"
              variant="outlined"
              clearable
              hide-details
              class="lpr-head-search"
            />
          </div>
        </div>

        <div class="lpr-card-body">
          <div v-if="filteredPackages.length === 0" class="lpr-empty-box">
            <div class="lpr-empty-box__icon">
              <v-icon icon="mdi-package-variant" size="26" />
            </div>
            <div class="lpr-empty-box__title">暂无匹配的本地仓库插件</div>
            <small>可在上方上传 .zip / .py 插件包，或将宿主已安装插件导入至本地仓库</small>
          </div>

          <div v-else class="lpr-pkg-grid">
            <div
              v-for="pkg in filteredPackages"
              :key="`${pkg.repo_path}::${pkg.package_generation}::${pkg.plugin_id}`"
              class="lpr-pkg-tile"
              :class="{ 'lpr-pkg-tile--modified': pkg.sync_status === 'modified' }"
            >
              <div class="lpr-pkg-tile__head">
                <div class="lpr-avatar lpr-avatar--sm">
                  <img
                    v-if="isHttpIcon(pkg.icon)"
                    :src="pkg.icon"
                    alt="icon"
                    @error="onImgFallback"
                  />
                  <v-icon v-else icon="mdi-puzzle-outline" size="19" color="#3b82f6" />
                </div>

                <div class="min-w-0 flex-grow-1">
                  <div class="d-flex align-center flex-wrap ga-1">
                    <span class="lpr-pkg-tile__name">{{ pkg.name }}</span>
                    <span class="lpr-badge lpr-badge--blue">v{{ pkg.version || '0.0.0' }}</span>
                    <span
                      class="lpr-badge"
                      :class="`lpr-badge--${syncBadgeMeta(pkg.sync_status).tone}`"
                    >
                      {{ syncBadgeMeta(pkg.sync_status).label }}
                    </span>
                    <span v-if="pkg.is_vue_federation" class="lpr-badge lpr-badge--cyan">
                      Vue
                    </span>
                    <span
                      v-if="pkg.is_vue_federation && pkg.has_frontend_bundle === false"
                      class="lpr-badge lpr-badge--rose"
                    >
                      缺少前端产物
                    </span>
                  </div>

                  <div class="lpr-pkg-tile__sub">
                    <code>{{ pkg.plugin_id }}</code>
                    <span v-if="pkg.installed && pkg.runtime_version">
                      · 运行态 v{{ pkg.runtime_version }}
                    </span>
                    <span> · {{ shortRepoName(pkg.repo_path) }}</span>
                    <button
                      v-if="pkg.backup_count > 0"
                      type="button"
                      class="lpr-inline-link"
                      @click="scrollToBackups(pkg.plugin_id)"
                    >
                      · {{ pkg.backup_count }} 份快照
                    </button>
                  </div>
                </div>
              </div>

              <div class="lpr-pkg-tile__desc">
                {{ pkg.description || '暂无插件简介' }}
              </div>

              <div v-if="!pkg.compatible && pkg.compatibility_message" class="lpr-pkg-tile__err">
                {{ pkg.compatibility_message }}
              </div>
              <div
                v-else-if="pkg.is_vue_federation && pkg.has_frontend_bundle === false"
                class="lpr-pkg-tile__err"
              >
                缺少前端构建产物（dist/assets/remoteEntry.js），请先构建并打包完整 ZIP 后再安装
              </div>

              <div class="lpr-pkg-tile__actions">
                <v-btn
                  size="small"
                  class="lpr-qbtn"
                  :class="
                    pkg.sync_status === 'modified' ? 'lpr-qbtn--amber' : 'lpr-qbtn--emerald'
                  "
                  :disabled="!pkg.compatible || pkg.has_frontend_bundle === false"
                  :loading="busyKey === `install:${pkg.plugin_id}`"
                  @click="handleInstallRepoPackage(pkg)"
                >
                  {{
                    !pkg.installed
                      ? '安装'
                      : pkg.sync_status === 'modified'
                      ? '同步重装'
                      : '重装'
                  }}
                </v-btn>

                <v-btn
                  v-if="pkg.installed"
                  size="small"
                  class="lpr-qbtn lpr-qbtn--blue"
                  :loading="busyKey === `reload:${pkg.plugin_id}`"
                  @click="handleReloadPackage(pkg)"
                >
                  热重载
                </v-btn>

                <v-btn
                  size="small"
                  class="lpr-qbtn lpr-qbtn--cyan"
                  @click="openMetadataModal(pkg)"
                >
                  元数据
                </v-btn>

                <v-btn
                  size="small"
                  class="lpr-qbtn lpr-qbtn--violet"
                  @click="openQuickSnapshotModal(pkg.plugin_id, 'local_repo', pkg.repo_path)"
                >
                  拍快照
                </v-btn>

                <v-btn
                  size="small"
                  class="lpr-qbtn lpr-qbtn--slate"
                  :loading="busyKey === `export:${pkg.plugin_id}`"
                  @click="handleExportReleaseZip(pkg, false)"
                >
                  导出 ZIP
                </v-btn>

                <v-spacer />

                <v-menu location="bottom end" :offset="6">
                  <template #activator="{ props: menuProps }">
                    <v-btn
                      v-bind="menuProps"
                      size="x-small"
                      variant="text"
                      icon="mdi-dots-horizontal"
                      title="更多操作"
                    />
                  </template>
                  <div class="lpr-menu">
                    <button
                      type="button"
                      class="lpr-menu__item"
                      title="编辑 package.v3.json 中的插件元数据"
                      @click="openMetadataModal(pkg)"
                    >
                      <span class="lpr-menu__icon lpr-menu__icon--cyan">
                        <v-icon icon="mdi-file-document-edit-outline" size="14" />
                      </span>
                      <span class="lpr-menu__label">编辑元数据</span>
                    </button>
                    <button
                      v-if="pkg.package_generation === 'v3'"
                      type="button"
                      class="lpr-menu__item"
                      title="从 __init__.py 重新解析 AST 并同步索引"
                      @click="handleSyncIndexFromAst(pkg)"
                    >
                      <span class="lpr-menu__icon lpr-menu__icon--blue">
                        <v-icon icon="mdi-code-json" size="14" />
                      </span>
                      <span class="lpr-menu__label">同步索引</span>
                    </button>
                    <button
                      v-if="pkg.is_vue_federation"
                      type="button"
                      class="lpr-menu__item"
                      title="导出已剔除前端开发源码的纯产物 ZIP"
                      @click="handleExportReleaseZip(pkg, true)"
                    >
                      <span class="lpr-menu__icon lpr-menu__icon--emerald">
                        <v-icon icon="mdi-package-down" size="14" />
                      </span>
                      <span class="lpr-menu__label">导出纯产物</span>
                    </button>
                    <button
                      type="button"
                      class="lpr-menu__item"
                      title="查看该插件的历史调试快照记录"
                      @click="scrollToBackups(pkg.plugin_id)"
                    >
                      <span class="lpr-menu__icon lpr-menu__icon--amber">
                        <v-icon icon="mdi-history" size="14" />
                      </span>
                      <span class="lpr-menu__label">快照记录</span>
                    </button>
                    <div class="lpr-menu__divider" />
                    <button
                      type="button"
                      class="lpr-menu__item lpr-menu__item--danger"
                      title="从本地仓库移除源码与索引（移除前自动留存快照）"
                      @click="handleDeleteRepoPackage(pkg)"
                    >
                      <span class="lpr-menu__icon lpr-menu__icon--rose">
                        <v-icon icon="mdi-delete-outline" size="14" />
                      </span>
                      <span class="lpr-menu__label">移出仓库</span>
                    </button>
                  </div>
                </v-menu>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 底部卡片：调试备份中心 -->
      <div ref="backupsSectionRef">
        <div class="lpr-card">
          <div class="lpr-card-title lpr-card-title--amber lpr-card-title--wrap">
            <div class="d-flex align-center">
              <v-icon icon="mdi-shield-refresh-outline" size="18" color="#f59e0b" class="mr-2" />
              <span>调试备份中心</span>
              <span class="lpr-card-sub">独立多版本快照 · 原生本地仓库一致性恢复</span>
            </div>

            <div class="d-flex align-center flex-wrap ga-2">
              <button
                v-if="filteredBackupGroups.length > 0"
                type="button"
                class="lpr-filter-pill"
                :class="{ 'lpr-filter-pill--rose': backupBatchMode }"
                @click="toggleBackupBatchMode"
              >
                <v-icon
                  :icon="
                    backupBatchMode
                      ? 'mdi-checkbox-multiple-marked'
                      : 'mdi-checkbox-multiple-blank-outline'
                  "
                  size="13"
                  class="mr-1"
                />
                {{ backupBatchMode ? '退出批量' : '批量删除' }}
              </button>

              <button
                v-if="filteredBackupGroups.length > 1"
                type="button"
                class="lpr-filter-pill"
                @click="toggleAllBackupGroups"
              >
                <v-icon
                  :icon="
                    allBackupGroupsExpanded
                      ? 'mdi-unfold-less-horizontal'
                      : 'mdi-unfold-more-horizontal'
                  "
                  size="13"
                  class="mr-1"
                />
                {{ allBackupGroupsExpanded ? '全部折叠' : '全部展开' }}
              </button>

              <button
                type="button"
                class="lpr-filter-pill"
                :class="{ 'lpr-filter-pill--amber': backupOnlyPinned }"
                @click="backupOnlyPinned = !backupOnlyPinned"
              >
                <v-icon
                  :icon="backupOnlyPinned ? 'mdi-star' : 'mdi-star-outline'"
                  size="12"
                  class="mr-1"
                />
                仅看星标锁定
              </button>

              <v-text-field
                v-model="backupSearch"
                placeholder="筛选快照或备注..."
                prepend-inner-icon="mdi-magnify"
                density="compact"
                variant="outlined"
                clearable
                hide-details
                class="lpr-head-search"
              />
            </div>
          </div>

          <div class="lpr-backups-body">
            <!-- 批量删除工具条（纯 CSS Grid 0fr/1fr 平滑折叠，避免 margin/padding 收尾卡顿） -->
            <div
              class="lpr-batch-collapse"
              :class="{
                'lpr-batch-collapse--open': backupBatchMode && filteredBackupGroups.length > 0,
              }"
              :aria-hidden="!(backupBatchMode && filteredBackupGroups.length > 0)"
            >
              <div class="lpr-batch-collapse__inner">
                <div class="lpr-batch-collapse__spacer">
                  <div class="lpr-batch-bar">
                    <div class="d-flex align-center flex-wrap ga-2">
                      <span class="lpr-batch-bar__count">
                        已选 <b>{{ selectedBackupItems.length }}</b> 份快照
                      </span>
                      <button
                        type="button"
                        class="lpr-mini-textbtn"
                        :tabindex="backupBatchMode ? 0 : -1"
                        @click="selectAllVisibleBackups"
                      >
                        全选当前
                      </button>
                      <button
                        type="button"
                        class="lpr-mini-textbtn"
                        :tabindex="backupBatchMode ? 0 : -1"
                        @click="selectVisibleUnpinnedBackups"
                      >
                        仅选未星标
                      </button>
                      <button
                        v-if="selectedBackupItems.length > 0"
                        type="button"
                        class="lpr-mini-textbtn"
                        :tabindex="backupBatchMode ? 0 : -1"
                        @click="clearBackupSelection"
                      >
                        清空选择
                      </button>
                    </div>

                    <div class="d-flex align-center ga-2">
                      <v-btn
                        size="small"
                        class="lpr-qbtn lpr-qbtn--slate"
                        :disabled="batchDeletingBackups"
                        :tabindex="backupBatchMode ? 0 : -1"
                        @click="toggleBackupBatchMode"
                      >
                        取消
                      </v-btn>
                      <v-btn
                        size="small"
                        class="lpr-qbtn lpr-qbtn--rose"
                        :disabled="selectedBackupItems.length === 0"
                        :loading="batchDeletingBackups"
                        :tabindex="backupBatchMode ? 0 : -1"
                        @click="handleBatchDeleteBackups"
                      >
                        <v-icon icon="mdi-delete-sweep-outline" size="15" class="mr-1" />
                        批量删除 ({{ selectedBackupItems.length }})
                      </v-btn>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div v-if="filteredBackupGroups.length === 0" class="lpr-empty-box">
              <div class="lpr-empty-box__icon">
                <v-icon icon="mdi-history" size="26" />
              </div>
              <div class="lpr-empty-box__title">暂无匹配的调试快照</div>
              <small>升级或覆盖插件时会自动拍下快照，也可点击上方「创建快照」随时留档</small>
            </div>

            <div v-else class="d-flex flex-column ga-3">
              <div
                v-for="entry in backupGroupRenderList"
                :key="entry.group.dir_name"
                class="lpr-bgroup"
                :class="{ 'lpr-bgroup--open': entry.expanded }"
              >
                <div
                  class="lpr-bgroup__head"
                  :class="{
                    'lpr-bgroup__head--collapsed': !entry.expanded,
                  }"
                  @click="toggleBackupGroup(entry.group)"
                >
                  <div class="d-flex align-center flex-wrap ga-2 min-w-0 flex-grow-1">
                    <div class="lpr-bgroup__lead">
                      <span
                        class="lpr-chk-slot lpr-chk-slot--head"
                        :class="{ 'lpr-chk-slot--open': backupBatchMode }"
                        :aria-hidden="!backupBatchMode"
                      >
                        <button
                          type="button"
                          class="lpr-chk"
                          :class="{
                            'lpr-chk--checked': entry.checkState === 'all',
                            'lpr-chk--partial': entry.checkState === 'partial',
                          }"
                          :tabindex="backupBatchMode ? 0 : -1"
                          title="全选 / 取消全选该插件快照"
                          @click.stop="toggleBackupGroupSelection(entry.group)"
                        >
                          <v-icon
                            v-if="entry.checkState === 'all'"
                            icon="mdi-check"
                            size="13"
                          />
                          <v-icon
                            v-else-if="entry.checkState === 'partial'"
                            icon="mdi-minus"
                            size="13"
                          />
                        </button>
                      </span>

                      <span
                        class="lpr-bgroup__chevron"
                        :class="{
                          'lpr-bgroup__chevron--open': entry.expanded,
                        }"
                      >
                        <v-icon icon="mdi-chevron-right" size="16" />
                      </span>
                    </div>

                    <div class="lpr-bgroup__avatar">
                      <img
                        v-if="isHttpIcon(entry.group.plugin_icon)"
                        :src="entry.group.plugin_icon"
                        alt="icon"
                        @error="onImgFallback"
                      />
                      <v-icon v-else icon="mdi-history" size="15" color="#f59e0b" />
                    </div>

                    <span class="lpr-bgroup__name">{{ entry.group.plugin_name }}</span>
                    <code class="lpr-bgroup__id">{{ entry.group.plugin_id }}</code>
                    <span class="lpr-badge lpr-badge--blue">
                      {{ entry.group.backups.length }} 份快照
                    </span>
                    <span
                      v-if="entry.pinnedCount > 0"
                      class="lpr-badge lpr-badge--amber"
                    >
                      ★ {{ entry.pinnedCount }}
                    </span>
                    <span class="lpr-bgroup__ver">
                      本地仓 {{ entry.group.current_repo_version ? `v${entry.group.current_repo_version}` : '无' }}
                      / 运行态
                      {{
                        entry.group.current_runtime_version ? `v${entry.group.current_runtime_version}` : '未装'
                      }}
                    </span>
                  </div>

                  <div class="d-flex align-center ga-1 flex-shrink-0" @click.stop>
                    <button
                      type="button"
                      class="lpr-mini-textbtn"
                      @click="openQuickSnapshotModal(entry.group.plugin_id, 'auto', '')"
                    >
                      + 新快照
                    </button>
                    <button
                      type="button"
                      class="lpr-mini-textbtn lpr-mini-textbtn--danger"
                      @click="handleClearUnpinnedBackups(entry.group)"
                    >
                      清理未星标
                    </button>
                  </div>
                </div>

                <div
                  class="lpr-bgroup__collapse"
                  :class="{ 'lpr-bgroup__collapse--open': entry.expanded }"
                  :aria-hidden="!entry.expanded"
                >
                  <div class="lpr-bgroup__rows">
                    <div
                      v-for="rec in entry.group.backups"
                      :key="rec.backup_id"
                      class="lpr-brow"
                      :class="{
                        'lpr-brow--pinned': rec.pinned,
                        'lpr-brow--selected': backupBatchMode && isBackupSelected(rec),
                        'lpr-brow--selectable': backupBatchMode,
                      }"
                      @click="backupBatchMode && toggleBackupSelection(rec)"
                    >
                    <div class="lpr-brow__left">
                      <div class="lpr-brow__lead">
                        <span
                          class="lpr-chk-slot lpr-chk-slot--row"
                          :class="{ 'lpr-chk-slot--open': backupBatchMode }"
                          :aria-hidden="!backupBatchMode"
                        >
                          <button
                            type="button"
                            class="lpr-chk"
                            :class="{ 'lpr-chk--checked': isBackupSelected(rec) }"
                            :tabindex="backupBatchMode ? 0 : -1"
                            title="勾选此快照"
                            @click.stop="toggleBackupSelection(rec)"
                          >
                            <v-icon v-if="isBackupSelected(rec)" icon="mdi-check" size="13" />
                          </button>
                        </span>

                        <button
                          type="button"
                          class="lpr-star-btn"
                          :class="{ 'lpr-star-btn--active': rec.pinned }"
                          :title="
                            rec.pinned
                              ? '已星标锁定（免于自动清理），点击取消'
                              : '点击星标锁定此快照'
                          "
                          @click.stop="toggleBackupPin(rec)"
                        >
                          <v-icon :icon="rec.pinned ? 'mdi-star' : 'mdi-star-outline'" size="15" />
                        </button>
                      </div>

                      <div class="min-w-0 flex-grow-1">
                        <div class="d-flex align-center flex-wrap ga-2">
                          <span class="lpr-badge lpr-badge--blue">v{{ rec.version }}</span>
                          <span
                            class="lpr-badge"
                            :class="
                              rec.capture_source === 'local_repo'
                                ? 'lpr-badge--emerald'
                                : 'lpr-badge--violet'
                            "
                          >
                            {{ rec.capture_source === 'local_repo' ? '本地仓' : '运行态' }}
                          </span>
                          <span class="lpr-brow__time">{{ rec.created_at }}</span>
                          <span class="lpr-brow__size">{{ formatBytes(rec.size_bytes) }}</span>
                        </div>

                        <div
                          v-if="editingNoteId === rec.backup_id"
                          class="d-flex align-center ga-1 mt-1"
                        >
                          <v-text-field
                            v-model="editingNoteText"
                            placeholder="输入快照备注..."
                            density="compact"
                            variant="outlined"
                            hide-details
                            autofocus
                            class="lpr-input"
                            @keyup.enter="saveBackupNote(rec)"
                          />
                          <v-btn
                            size="small"
                            class="lpr-qbtn lpr-qbtn--blue"
                            @click="saveBackupNote(rec)"
                          >
                            保存
                          </v-btn>
                          <v-btn
                            size="small"
                            class="lpr-qbtn lpr-qbtn--slate"
                            @click="editingNoteId = ''"
                          >
                            取消
                          </v-btn>
                        </div>
                        <div v-else class="lpr-brow__note" @click.stop="startEditNote(rec)">
                          <v-icon icon="mdi-pencil-outline" size="12" class="mr-1" />
                          {{ rec.note || '点击添加调试备注...' }}
                        </div>
                      </div>
                    </div>

                    <div class="lpr-brow__right" @click.stop>
                      <v-btn
                        size="small"
                        class="lpr-qbtn lpr-qbtn--emerald"
                        :loading="busyKey === `restore:${rec.backup_id}`"
                        @click="handleRestoreBackup(rec, true)"
                      >
                        恢复安装
                      </v-btn>
                      <v-btn
                        size="small"
                        class="lpr-qbtn lpr-qbtn--blue"
                        title="仅将快照源码与索引回写至本地仓库，暂不调用宿主网关安装"
                        :loading="busyKey === `restore-repo:${rec.backup_id}`"
                        @click="handleRestoreBackup(rec, false)"
                      >
                        回写仓库
                      </v-btn>
                      <v-btn
                        size="x-small"
                        variant="text"
                        icon="mdi-download-outline"
                        title="下载快照 ZIP"
                        @click="handleDownloadBackupZip(rec)"
                      />
                      <v-btn
                        size="x-small"
                        variant="text"
                        color="error"
                        icon="mdi-delete-outline"
                        title="删除此快照"
                        @click="handleDeleteSingleBackup(rec)"
                      />
                    </div>
                  </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- ==================== 二级拟态弹窗 1：多本地仓库目录管理 ==================== -->
    <v-dialog v-model="repoManagerDialog" max-width="700" scrollable>
      <div class="lpr-modal">
        <div class="lpr-modal__header">
          <div class="lpr-modal__avatar lpr-modal__avatar--blue">
            <v-icon icon="mdi-folder-network-outline" size="22" />
          </div>
          <div class="lpr-modal__info">
            <div class="lpr-modal__name">多本地插件仓库目录管理</div>
            <div class="lpr-modal__decor">
              管理宿主本地插件仓库登记顺序、目录初始化、删除与默认入库仓库
            </div>
          </div>
          <v-btn icon variant="text" size="small" @click="repoManagerDialog = false">
            <v-icon icon="mdi-close" />
          </v-btn>
        </div>

        <div class="lpr-modal__body">
          <div class="lpr-dialog-tip" :class="{ 'lpr-dialog-tip--amber': overview.env_locked }">
            {{
              overview.env_locked
                ? overview.env_lock_hint
                : '新增、移除或调整仓库优先级后，系统会自动通知宿主刷新目录热重载监听。'
            }}
          </div>

          <div v-if="!overview.env_locked" class="lpr-form-block mt-3">
            <div class="lpr-form-block__label">登记新本地仓库目录</div>
            <div class="lpr-add-repo-row">
              <v-text-field
                v-model="newRepoPathInput"
                placeholder="输入新本地仓库目录（如 /config/plugin-repo-dev）"
                prepend-inner-icon="mdi-folder-plus-outline"
                density="compact"
                variant="outlined"
                hide-details
                class="lpr-modal-input flex-grow-1"
                @keyup.enter="handleAddRepo"
              />
              <v-btn
                v-if="canSelectServerDirectory"
                variant="flat"
                class="lpr-btn-cta lpr-btn-cta--blue lpr-btn-field"
                @click="pickNewRepoDir"
              >
                <v-icon icon="mdi-folder-search-outline" size="15" class="mr-1" />浏览
              </v-btn>
              <v-btn
                variant="flat"
                class="lpr-btn-cta lpr-btn-cta--blue lpr-btn-field"
                :loading="mutatingRepo"
                @click="handleAddRepo"
              >
                <v-icon icon="mdi-plus" size="15" class="mr-1" />登记初始化
              </v-btn>
            </div>
          </div>

          <div class="lpr-form-block mt-4">
            <div class="lpr-form-block__label">当前仓库列表 ({{ repos.length }})</div>
            <div class="d-flex flex-column ga-2">
              <div v-for="(repo, idx) in repos" :key="repo.repo_id" class="lpr-repo-card">
                <div class="lpr-repo-card__top">
                  <v-icon
                    :icon="repo.is_default_managed ? 'mdi-folder-star-outline' : 'mdi-folder-outline'"
                    size="18"
                    color="#3b82f6"
                    class="flex-shrink-0"
                  />
                  <code class="lpr-repo-card__path">{{ repo.path }}</code>
                </div>

                <div class="lpr-repo-card__bottom">
                  <div class="d-flex align-center flex-wrap ga-1">
                    <span v-if="repo.is_default_managed" class="lpr-badge lpr-badge--blue">
                      默认入库
                    </span>
                    <span
                      class="lpr-badge"
                      :class="repo.registered ? 'lpr-badge--emerald' : 'lpr-badge--amber'"
                    >
                      {{ repo.registered ? `优先级 #${repo.order + 1}` : '待登记' }}
                    </span>
                    <span
                      class="lpr-badge"
                      :class="repo.writable ? 'lpr-badge--cyan' : 'lpr-badge--rose'"
                    >
                      {{ repo.writable ? '可写' : '只读' }}
                    </span>
                    <span class="lpr-repo-card__stat">
                      · {{ repo.package_count }} 插件 ·
                      {{ repo.has_v3_index ? 'V3 索引就绪' : '未初始化' }}
                    </span>
                  </div>

                  <div class="d-flex align-center ga-1">
                    <v-btn
                      size="small"
                      class="lpr-qbtn lpr-qbtn--cyan"
                      @click="openRepoIndexModal(repo.path)"
                    >
                      编辑索引
                    </v-btn>
                    <v-btn
                      v-if="!repo.has_v3_index && repo.writable"
                      size="small"
                      class="lpr-qbtn lpr-qbtn--emerald"
                      :loading="mutatingRepo"
                      @click="handleRepoAction({ action: 'init', path: repo.path })"
                    >
                      初始化
                    </v-btn>
                    <v-btn
                      v-if="!repo.registered && !overview.env_locked"
                      size="small"
                      class="lpr-qbtn lpr-qbtn--blue"
                      :loading="mutatingRepo"
                      @click="handleRepoAction({ action: 'add', path: repo.path })"
                    >
                      登记
                    </v-btn>
                    <v-btn
                      v-if="!repo.is_default_managed && repo.writable"
                      size="small"
                      class="lpr-qbtn lpr-qbtn--slate"
                      :loading="mutatingRepo"
                      @click="handleRepoAction({ action: 'set_default', path: repo.path })"
                    >
                      设默认
                    </v-btn>
                    <v-btn
                      v-if="repo.registered && !overview.env_locked"
                      size="x-small"
                      variant="text"
                      icon="mdi-arrow-up"
                      :disabled="idx === 0"
                      @click="moveRepoOrder(repo.path, -1)"
                    />
                    <v-btn
                      v-if="repo.registered && !overview.env_locked"
                      size="x-small"
                      variant="text"
                      icon="mdi-arrow-down"
                      :disabled="isLastRegisteredRepo(repo.path)"
                      @click="moveRepoOrder(repo.path, 1)"
                    />
                    <v-btn
                      v-if="repo.registered && !overview.env_locked"
                      size="x-small"
                      variant="text"
                      icon="mdi-link-off"
                      title="仅解除宿主登记（保留磁盘文件）"
                      @click="handleUnregisterRepo(repo)"
                    />
                    <v-btn
                      v-if="(!repo.registered || !overview.env_locked) && repo.writable"
                      size="x-small"
                      variant="text"
                      color="error"
                      icon="mdi-delete-outline"
                      title="删除仓库（解除登记并删除磁盘仓库目录）"
                      @click="handleDeleteRepo(repo)"
                    />
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="lpr-modal__footer">
          <v-btn variant="flat" class="lpr-btn-cancel" @click="repoManagerDialog = false">
            关闭
          </v-btn>
        </div>
      </div>
    </v-dialog>

    <!-- ==================== 二级拟态弹窗 2：导入宿主已装插件 ==================== -->
    <v-dialog v-model="importDialog" max-width="600" scrollable>
      <div class="lpr-modal">
        <div class="lpr-modal__header">
          <div class="lpr-modal__avatar lpr-modal__avatar--violet">
            <v-icon icon="mdi-application-import" size="22" />
          </div>
          <div class="lpr-modal__info">
            <div class="lpr-modal__name">导入宿主已安装插件</div>
            <div class="lpr-modal__decor">
              复制运行目录源码至本地仓库、自动生成索引并转为本地开发态
            </div>
          </div>
          <v-btn icon variant="text" size="small" @click="importDialog = false">
            <v-icon icon="mdi-close" />
          </v-btn>
        </div>

        <div class="lpr-modal__body">
          <div class="lpr-form-block">
            <div class="lpr-form-block__label">1. 选择导入目标本地仓库</div>
            <v-select
              v-model="importForm.repo_path"
              :items="writableRepoSelectItems"
              item-title="title"
              item-value="value"
              density="compact"
              variant="outlined"
              hide-details
              class="lpr-modal-input"
            />
          </div>

          <div class="lpr-form-block mt-4">
            <div class="lpr-form-block__label">2. 选择宿主已安装物理插件</div>
            <v-autocomplete
              v-model="importForm.plugin_id"
              :items="importCandidateOptions"
              item-title="title"
              item-value="value"
              placeholder="输入关键字检索已安装插件..."
              no-data-text="暂无匹配的已安装插件"
              prepend-inner-icon="mdi-puzzle-search-outline"
              density="compact"
              variant="outlined"
              clearable
              :loading="loadingCandidates"
              hide-details
              class="lpr-modal-input"
            />
          </div>

          <div v-if="selectedImportCandidate" class="lpr-preview-card mt-3">
            <div class="lpr-avatar lpr-avatar--sm">
              <img
                v-if="isHttpIcon(selectedImportCandidate.plugin_icon)"
                :src="selectedImportCandidate.plugin_icon"
                alt="icon"
                @error="onImgFallback"
              />
              <v-icon v-else icon="mdi-puzzle-outline" size="18" color="#8b5cf6" />
            </div>
            <div class="min-w-0 flex-grow-1">
              <div class="d-flex align-center flex-wrap ga-1">
                <span class="font-weight-bold">{{ selectedImportCandidate.plugin_name }}</span>
                <span class="lpr-badge lpr-badge--blue">
                  v{{ selectedImportCandidate.plugin_version || '0.0.0' }}
                </span>
                <span
                  v-if="selectedImportCandidate.in_local_repo"
                  class="lpr-badge lpr-badge--amber"
                >
                  将覆盖本地仓同名副本
                </span>
              </div>
              <div class="lpr-preview-card__sub">
                <code>{{ selectedImportCandidate.plugin_id }}</code>
                <span v-if="selectedImportCandidate.plugin_desc">
                  · {{ selectedImportCandidate.plugin_desc }}
                </span>
              </div>
            </div>
          </div>

          <div class="lpr-form-block mt-4">
            <div class="lpr-form-block__label">3. 导入附加策略</div>
            <div class="d-flex flex-column ga-2">
              <div
                class="lpr-modal-switch"
                :class="{ 'lpr-modal-switch--active': importForm.create_baseline_backup }"
                style="--lpr-accent: 245, 158, 11"
                @click="importForm.create_baseline_backup = !importForm.create_baseline_backup"
              >
                <div class="min-w-0">
                  <div class="lpr-modal-switch__title">同时留存运行态基线快照</div>
                  <div class="lpr-modal-switch__desc">
                    导入前自动在备份中心保留原始版本快照，随时可一键回滚
                  </div>
                </div>
                <UiSwitch
                  v-model="importForm.create_baseline_backup"
                  tone="amber"
                  size="sm"
                  label="留存基线快照"
                />
              </div>

              <div
                class="lpr-modal-switch"
                :class="{ 'lpr-modal-switch--active': importForm.rebind_via_host }"
                style="--lpr-accent: 16, 185, 129"
                @click="importForm.rebind_via_host = !importForm.rebind_via_host"
              >
                <div class="min-w-0">
                  <div class="lpr-modal-switch__title">经宿主网关切换为本地开发绑定</div>
                  <div class="lpr-modal-switch__desc">
                    建立本地仓库开发绑定，后续修改本地仓库源码即可直接同步调试
                  </div>
                </div>
                <UiSwitch
                  v-model="importForm.rebind_via_host"
                  tone="emerald"
                  size="sm"
                  label="切换为本地开发绑定"
                />
              </div>
            </div>
          </div>
        </div>

        <div class="lpr-modal__footer">
          <v-btn variant="flat" class="lpr-btn-cancel" @click="importDialog = false">取消</v-btn>
          <v-btn
            variant="flat"
            class="lpr-btn-cta lpr-btn-cta--violet"
            :disabled="!importForm.plugin_id"
            :loading="importingPlugin"
            @click="submitImportInstalled"
          >
            <v-icon icon="mdi-application-import" size="15" class="mr-1" />确认导入
          </v-btn>
        </div>
      </div>
    </v-dialog>

    <!-- ==================== 二级拟态弹窗 3：手动创建调试快照 ==================== -->
    <v-dialog v-model="snapshotModal" max-width="560" scrollable>
      <div class="lpr-modal">
        <div class="lpr-modal__header">
          <div class="lpr-modal__avatar lpr-modal__avatar--amber">
            <v-icon icon="mdi-camera-outline" size="22" />
          </div>
          <div class="lpr-modal__info">
            <div class="lpr-modal__name">创建独立调试快照</div>
            <div class="lpr-modal__decor">归档插件完整源码与索引元数据，支持星标防淘汰</div>
          </div>
          <v-btn icon variant="text" size="small" @click="snapshotModal = false">
            <v-icon icon="mdi-close" />
          </v-btn>
        </div>

        <div class="lpr-modal__body">
          <div class="lpr-form-block">
            <div class="lpr-form-block__label">1. 选择目标插件</div>
            <v-autocomplete
              v-model="snapshotForm.plugin_id"
              :items="snapshotPluginOptions"
              item-title="title"
              item-value="value"
              placeholder="选择本地仓库或已安装插件..."
              no-data-text="暂无可选插件"
              prepend-inner-icon="mdi-puzzle-outline"
              density="compact"
              variant="outlined"
              clearable
              hide-details
              class="lpr-modal-input"
            />
          </div>

          <div class="lpr-form-block mt-4">
            <div class="lpr-form-block__label">2. 选择快照采集来源</div>
            <div class="lpr-source-grid">
              <button
                v-for="src in captureSourceCards"
                :key="src.value"
                type="button"
                class="lpr-source-card"
                :class="{ 'lpr-source-card--active': snapshotForm.capture_source === src.value }"
                @click="snapshotForm.capture_source = src.value"
              >
                <v-icon :icon="src.icon" size="18" class="mb-1" />
                <div class="lpr-source-card__title">{{ src.title }}</div>
                <div class="lpr-source-card__desc">{{ src.desc }}</div>
              </button>
            </div>
          </div>

          <div class="lpr-form-block mt-4">
            <div class="lpr-form-block__label">3. 快照备注与锁定保护</div>
            <v-text-field
              v-model="snapshotForm.note"
              placeholder="选填备注，例如：重构接口前的稳定可用版"
              prepend-inner-icon="mdi-note-text-outline"
              density="compact"
              variant="outlined"
              hide-details
              class="lpr-modal-input mb-3"
            />

            <div
              class="lpr-modal-switch"
              :class="{ 'lpr-modal-switch--active': snapshotForm.pinned }"
              style="--lpr-accent: 245, 158, 11"
              @click="snapshotForm.pinned = !snapshotForm.pinned"
            >
              <div class="min-w-0">
                <div class="lpr-modal-switch__title">设为星标锁定快照</div>
                <div class="lpr-modal-switch__desc">
                  永久保留此快照，豁免自动容量清理配额
                </div>
              </div>
              <UiSwitch
                v-model="snapshotForm.pinned"
                tone="amber"
                size="sm"
                label="设为星标锁定快照"
              />
            </div>
          </div>
        </div>

        <div class="lpr-modal__footer">
          <v-btn variant="flat" class="lpr-btn-cancel" @click="snapshotModal = false">取消</v-btn>
          <v-btn
            variant="flat"
            class="lpr-btn-cta lpr-btn-cta--amber"
            :disabled="!snapshotForm.plugin_id"
            :loading="creatingSnapshot"
            @click="submitCreateSnapshot"
          >
            <v-icon icon="mdi-camera" size="15" class="mr-1" />立即拍快照
          </v-btn>
        </div>
      </div>
    </v-dialog>

    <!-- ==================== 二级拟态弹窗 4：插件元数据可视化编辑器 ==================== -->
    <v-dialog v-model="metadataModal" max-width="740" scrollable>
      <div class="lpr-modal">
        <div class="lpr-modal__header">
          <div class="lpr-modal__avatar lpr-modal__avatar--cyan">
            <v-icon icon="mdi-file-document-edit-outline" size="22" />
          </div>
          <div class="lpr-modal__info">
            <div class="d-flex align-center flex-wrap ga-2">
              <span class="lpr-modal__name">
                编辑插件元数据 · {{ metadataForm.plugin_id || '插件' }}
              </span>
              <span v-if="!metadataState.in_index && !metadataLoading" class="lpr-badge lpr-badge--amber">
                未收录（保存后写入索引）
              </span>
            </div>
            <div class="lpr-modal__decor">
              目标索引：{{ shortRepoName(metadataForm.repo_path) }}/{{ metadataIndexFilename }}
            </div>
          </div>
          <v-btn icon variant="text" size="small" @click="metadataModal = false">
            <v-icon icon="mdi-close" />
          </v-btn>
        </div>

        <div class="lpr-modal__body">
          <div v-if="metadataLoading" class="lpr-modal-loading">
            <v-progress-circular indeterminate color="primary" size="28" width="3" />
            <span>正在读取插件索引元数据...</span>
          </div>

          <template v-else>
            <!-- 顶部实时预览与双模式切换栏 -->
            <div class="lpr-meta-top mb-3">
              <div class="lpr-meta-preview">
                <div class="lpr-avatar lpr-avatar--sm">
                  <img
                    v-if="isHttpIcon(metadataForm.icon)"
                    :src="metadataForm.icon"
                    alt="icon"
                    @error="onImgFallback"
                  />
                  <v-icon v-else icon="mdi-puzzle-outline" size="18" color="#0ea5e9" />
                </div>
                <div class="min-w-0">
                  <div class="d-flex align-center flex-wrap ga-1">
                    <span class="font-weight-bold text-truncate">
                      {{ metadataForm.name || metadataForm.plugin_id }}
                    </span>
                    <span class="lpr-badge lpr-badge--blue">
                      v{{ metadataForm.version || '0.0.0' }}
                    </span>
                    <span
                      class="lpr-badge"
                      :class="
                        metadataState.compatible ? 'lpr-badge--emerald' : 'lpr-badge--rose'
                      "
                    >
                      {{ metadataState.compatible ? '运行时兼容' : '运行时不兼容' }}
                    </span>
                  </div>
                  <div class="lpr-meta-preview__sub">
                    <code>{{ metadataForm.plugin_id }}</code>
                    <span>
                      · {{ metadataState.source_dir_exists ? '物理源码目录就绪' : '仅索引条目' }}
                    </span>
                  </div>
                </div>
              </div>

              <div class="d-flex align-center flex-wrap ga-2">
                <div class="lpr-seg-bar">
                  <button
                    type="button"
                    class="lpr-seg-btn"
                    :class="{ 'lpr-seg-btn--active': metadataMode === 'visual' }"
                    @click="switchMetadataMode('visual')"
                  >
                    可视化表单
                  </button>
                  <button
                    type="button"
                    class="lpr-seg-btn"
                    :class="{ 'lpr-seg-btn--active': metadataMode === 'json' }"
                    @click="switchMetadataMode('json')"
                  >
                    JSON 片段
                  </button>
                </div>

                <v-btn
                  v-if="metadataState.source_dir_exists && metadataForm.package_generation === 'v3'"
                  size="small"
                  class="lpr-qbtn lpr-qbtn--emerald"
                  :loading="syncingSingleMeta"
                  @click="syncMetadataFromSourceAst"
                >
                  <v-icon icon="mdi-refresh" size="14" class="mr-1" />从源码提取
                </v-btn>
              </div>
            </div>

            <div
              v-if="!metadataState.compatible && metadataState.compatibility_message"
              class="lpr-dialog-tip lpr-dialog-tip--rose mb-3"
            >
              {{ metadataState.compatibility_message }}
            </div>

            <!-- 模式 1：可视化结构化表单 -->
            <div v-if="metadataMode === 'visual'" class="d-flex flex-column ga-3">
              <div class="lpr-meta-grid">
                <div class="lpr-field-item">
                  <label class="lpr-field-label">插件名称 (name) <span>*</span></label>
                  <v-text-field
                    v-model="metadataForm.name"
                    placeholder="显示在插件市场的名称"
                    density="compact"
                    variant="outlined"
                    hide-details
                    class="lpr-modal-input"
                  />
                </div>

                <div class="lpr-field-item">
                  <label class="lpr-field-label">版本号 (version) <span>*</span></label>
                  <v-text-field
                    v-model="metadataForm.version"
                    placeholder="例如：1.0.0"
                    density="compact"
                    variant="outlined"
                    hide-details
                    class="lpr-modal-input"
                  />
                </div>

                <div class="lpr-field-item">
                  <label class="lpr-field-label">分类标签 (labels)</label>
                  <v-text-field
                    v-model="metadataForm.labels"
                    placeholder="多个标签用英文逗号分隔，如 工具,站点"
                    density="compact"
                    variant="outlined"
                    hide-details
                    class="lpr-modal-input"
                  />
                </div>

                <div class="lpr-field-item">
                  <label class="lpr-field-label">作者 (author)</label>
                  <v-text-field
                    v-model="metadataForm.author"
                    placeholder="插件作者标识"
                    density="compact"
                    variant="outlined"
                    hide-details
                    class="lpr-modal-input"
                  />
                </div>

                <div class="lpr-field-item">
                  <label class="lpr-field-label">宿主版本约束 (system_version)</label>
                  <v-text-field
                    v-model="metadataForm.system_version"
                    placeholder="PEP 440 表达式，如 >=3.0.0"
                    density="compact"
                    variant="outlined"
                    hide-details
                    class="lpr-modal-input"
                  />
                </div>

                <div class="lpr-field-item">
                  <label class="lpr-field-label">权限等级 (level, 0-99)</label>
                  <v-text-field
                    v-model.number="metadataForm.level"
                    type="number"
                    min="0"
                    max="99"
                    density="compact"
                    variant="outlined"
                    hide-details
                    class="lpr-modal-input"
                  />
                </div>

                <div class="lpr-field-item">
                  <label class="lpr-field-label">图标地址或图标名 (icon)</label>
                  <v-text-field
                    v-model="metadataForm.icon"
                    placeholder="https://... 或内置图标文件名"
                    density="compact"
                    variant="outlined"
                    hide-details
                    class="lpr-modal-input"
                  />
                </div>

                <div class="lpr-field-item">
                  <label class="lpr-field-label">作者主页 (author_url)</label>
                  <v-text-field
                    v-model="metadataForm.author_url"
                    placeholder="https://github.com/..."
                    density="compact"
                    variant="outlined"
                    hide-details
                    class="lpr-modal-input"
                  />
                </div>
              </div>

              <div class="lpr-field-item">
                <label class="lpr-field-label">插件简介 (description)</label>
                <v-textarea
                  v-model="metadataForm.description"
                  placeholder="简要描述该插件的核心能力..."
                  rows="2"
                  auto-grow
                  density="compact"
                  variant="outlined"
                  hide-details
                  class="lpr-modal-input"
                />
              </div>

              <!-- 兼容与发布属性区 -->
              <div class="lpr-meta-toggles">
                <div
                  class="lpr-modal-switch"
                  :class="{ 'lpr-modal-switch--active': metadataForm.release === true }"
                  style="--lpr-accent: 14, 165, 233"
                  @click="toggleMetadataRelease"
                >
                  <div class="min-w-0">
                    <div class="lpr-modal-switch__title">启用 Release 归档加速 (release)</div>
                    <div class="lpr-modal-switch__desc">
                      开启时写入 <code>"release": true</code>，关闭时不写入该字段
                    </div>
                  </div>
                  <UiSwitch
                    :model-value="metadataForm.release === true"
                    tone="cyan"
                    size="sm"
                    label="启用 Release 归档加速"
                    @update:model-value="(val) => (metadataForm.release = val ? true : null)"
                  />
                </div>

                <div class="lpr-v3t-box">
                  <div class="min-w-0">
                    <div class="lpr-modal-switch__title">Free-Threaded 兼容标记 (v3t)</div>
                    <div class="lpr-modal-switch__desc">控制无 GIL Python 运行时的准入判定</div>
                  </div>
                  <div class="lpr-seg-bar">
                    <button
                      type="button"
                      class="lpr-seg-btn"
                      :class="{ 'lpr-seg-btn--active': metadataForm.v3t === null }"
                      @click="metadataForm.v3t = null"
                    >
                      未声明
                    </button>
                    <button
                      type="button"
                      class="lpr-seg-btn"
                      :class="{ 'lpr-seg-btn--emerald': metadataForm.v3t === true }"
                      @click="metadataForm.v3t = true"
                    >
                      兼容
                    </button>
                    <button
                      type="button"
                      class="lpr-seg-btn"
                      :class="{ 'lpr-seg-btn--rose': metadataForm.v3t === false }"
                      @click="metadataForm.v3t = false"
                    >
                      不兼容
                    </button>
                  </div>
                </div>
              </div>

              <!-- history 更新日志键值对编辑器 -->
              <div class="lpr-history-panel">
                <div class="lpr-history-panel__head">
                  <span class="lpr-form-block__label mb-0">
                    版本更新日志 (history · {{ metadataHistoryRows.length }})
                  </span>
                  <v-btn
                    size="small"
                    class="lpr-qbtn lpr-qbtn--cyan"
                    @click="addMetadataHistoryRow"
                  >
                    <v-icon icon="mdi-plus" size="14" class="mr-1" />新增版本记录
                  </v-btn>
                </div>

                <div v-if="metadataHistoryRows.length === 0" class="lpr-history-empty">
                  暂无历史更新记录，点击右上角「新增版本记录」添加版本说明。
                </div>
                <div v-else class="d-flex flex-column ga-2 mt-2">
                  <div
                    v-for="(row, hIdx) in metadataHistoryRows"
                    :key="hIdx"
                    class="lpr-history-row"
                  >
                    <v-text-field
                      v-model="row.version"
                      placeholder="如 v1.0.0"
                      density="compact"
                      variant="outlined"
                      hide-details
                      class="lpr-modal-input lpr-history-ver"
                    />
                    <v-text-field
                      v-model="row.note"
                      placeholder="该版本更新内容..."
                      density="compact"
                      variant="outlined"
                      hide-details
                      class="lpr-modal-input flex-grow-1"
                    />
                    <v-btn
                      size="x-small"
                      variant="text"
                      color="error"
                      icon="mdi-delete-outline"
                      title="删除此版本记录"
                      @click="removeMetadataHistoryRow(hIdx)"
                    />
                  </div>
                </div>
              </div>

              <div v-if="metadataExtraKeys.length > 0" class="lpr-dialog-tip">
                检测到并自动保留扩展自定义字段：
                <code v-for="k in metadataExtraKeys" :key="k" class="mr-1">{{ k }}</code>
                （如需编辑这些扩展字段，请切换至右上角「JSON 片段」模式）。
              </div>
            </div>

            <!-- 模式 2：单条目 JSON 片段编辑 -->
            <div v-else class="d-flex flex-column ga-2">
              <div class="lpr-code-bar">
                <div class="d-flex align-center ga-2">
                  <span
                    class="lpr-badge"
                    :class="metadataSnippetError ? 'lpr-badge--rose' : 'lpr-badge--emerald'"
                  >
                    {{ metadataSnippetError ? 'JSON 语法错误' : 'JSON 语法正常' }}
                  </span>
                  <span class="lpr-code-bar__hint">
                    编辑 <code>{{ metadataForm.plugin_id }}</code> 对应条目对象，切换回表单自动同步
                  </span>
                </div>
                <v-btn
                  size="small"
                  class="lpr-qbtn lpr-qbtn--blue"
                  @click="formatMetadataSnippet"
                >
                  格式化
                </v-btn>
              </div>

              <div v-if="metadataSnippetError" class="lpr-dialog-tip lpr-dialog-tip--rose">
                {{ metadataSnippetError }}
              </div>

              <textarea
                v-model="metadataSnippetText"
                class="lpr-code-editor"
                spellcheck="false"
                @keydown.tab.prevent="insertCodeTab($event, 'metadata')"
              />
            </div>
          </template>
        </div>

        <div class="lpr-modal__footer">
          <span class="lpr-modal__foot-hint">
            原子写入并自动校验 system_version 与宿主 1 MB 上限
          </span>
          <v-spacer />
          <v-btn variant="flat" class="lpr-btn-cancel" @click="metadataModal = false">取消</v-btn>
          <v-btn
            variant="flat"
            class="lpr-btn-cta lpr-btn-cta--cyan"
            :disabled="metadataLoading || (metadataMode === 'json' && Boolean(metadataSnippetError))"
            :loading="savingMetadata"
            @click="submitSaveMetadata"
          >
            <v-icon icon="mdi-content-save-outline" size="15" class="mr-1" />
            保存
          </v-btn>
        </div>
      </div>
    </v-dialog>

    <!-- ==================== 二级拟态弹窗 5：本地仓库 package.v3.json 全量索引编辑器 ==================== -->
    <v-dialog v-model="repoIndexModal" max-width="840" scrollable>
      <div class="lpr-modal">
        <div class="lpr-modal__header">
          <div class="lpr-modal__avatar lpr-modal__avatar--blue">
            <v-icon icon="mdi-code-json" size="22" />
          </div>
          <div class="lpr-modal__info">
            <div class="d-flex align-center flex-wrap ga-2">
              <span class="lpr-modal__name">本地插件仓库 package.v3.json 编辑器</span>
              <span v-if="repoIndexDirty" class="lpr-badge lpr-badge--amber">未保存修改</span>
            </div>
            <div class="lpr-modal__decor">
              直接编辑仓库全量索引 JSON、排查孤立条目或从 plugins.v3 源码 AST 一键补全
            </div>
          </div>
          <v-btn icon variant="text" size="small" @click="repoIndexModal = false">
            <v-icon icon="mdi-close" />
          </v-btn>
        </div>

        <div class="lpr-modal__body">
          <!-- 仓库切换与模式切换栏 -->
          <div class="lpr-index-top mb-3">
            <v-select
              v-model="repoIndexTargetPath"
              :items="allRepoSelectItems"
              item-title="title"
              item-value="value"
              density="compact"
              variant="outlined"
              hide-details
              class="lpr-modal-input flex-grow-1"
              @update:model-value="loadRepoIndexDocument"
            />

            <div class="lpr-seg-bar">
              <button
                type="button"
                class="lpr-seg-btn"
                :class="{ 'lpr-seg-btn--active': repoIndexView === 'source' }"
                @click="repoIndexView = 'source'"
              >
                JSON 源码
              </button>
              <button
                type="button"
                class="lpr-seg-btn"
                :class="{ 'lpr-seg-btn--active': repoIndexView === 'entries' }"
                @click="repoIndexView = 'entries'"
              >
                条目总览 ({{ repoIndexEntriesList.length }})
              </button>
            </div>
          </div>

          <div v-if="repoIndexLoading" class="lpr-modal-loading">
            <v-progress-circular indeterminate color="primary" size="28" width="3" />
            <span>正在读取本地仓库 package.v3.json...</span>
          </div>

          <template v-else>
            <!-- 索引文档状态与快捷操作条 -->
            <div class="lpr-index-status mb-3">
              <div class="lpr-index-status__left">
                <code class="lpr-index-path">{{ repoIndexDoc.index_file }}</code>
                <div class="d-flex align-center flex-wrap ga-1 mt-1">
                  <span
                    class="lpr-badge"
                    :class="repoIndexDoc.exists ? 'lpr-badge--emerald' : 'lpr-badge--amber'"
                  >
                    {{ repoIndexDoc.exists ? '文件已就绪' : '待创建（保存自动初始化）' }}
                  </span>
                  <span class="lpr-badge lpr-badge--blue">
                    {{ repoIndexEntriesList.length }} 条索引
                  </span>
                  <span class="lpr-badge lpr-badge--cyan">
                    {{ formatBytes(repoIndexByteSize) }} / 1 MB
                  </span>
                  <span
                    class="lpr-badge"
                    :class="repoIndexLiveError ? 'lpr-badge--rose' : 'lpr-badge--emerald'"
                  >
                    {{ repoIndexLiveError ? '语法/结构错误' : 'JSON 校验通过' }}
                  </span>
                  <span v-if="!repoIndexDoc.writable" class="lpr-badge lpr-badge--rose">
                    目录只读
                  </span>
                </div>
              </div>

              <div class="d-flex align-center flex-wrap ga-1">
                <v-btn
                  size="small"
                  class="lpr-qbtn lpr-qbtn--emerald"
                  :disabled="!repoIndexDoc.writable"
                  :loading="syncingAllRepoIndex"
                  @click="handleSyncAllRepoIndex"
                >
                  <v-icon icon="mdi-auto-fix" size="14" class="mr-1" />从源码补全
                </v-btn>
                <v-btn
                  size="small"
                  class="lpr-qbtn lpr-qbtn--blue"
                  @click="formatRepoIndexJson"
                >
                  格式化
                </v-btn>
                <v-btn
                  size="small"
                  class="lpr-qbtn lpr-qbtn--slate"
                  @click="loadRepoIndexDocument(repoIndexTargetPath)"
                >
                  重载
                </v-btn>
              </div>
            </div>

            <div v-if="repoIndexLiveError" class="lpr-dialog-tip lpr-dialog-tip--rose mb-3">
              {{ repoIndexLiveError }}
            </div>

            <!-- 视图 1：全量 JSON 源码编辑器 -->
            <div v-if="repoIndexView === 'source'">
              <textarea
                v-model="repoIndexRawJson"
                class="lpr-code-editor lpr-code-editor--tall"
                spellcheck="false"
                :readonly="!repoIndexDoc.writable"
                @keydown.tab.prevent="insertCodeTab($event, 'repo')"
              />
            </div>

            <!-- 视图 2：条目总览与未收录源码检测 -->
            <div v-else class="d-flex flex-column ga-2">
              <div v-if="repoIndexEntriesList.length === 0" class="lpr-history-empty">
                当前 package.v3.json 暂无任何插件条目；可点击右上角「从源码补全」自动扫描
                <code>plugins.v3/</code> 生成索引。
              </div>

              <div
                v-for="item in repoIndexEntriesList"
                :key="item.plugin_id"
                class="lpr-index-entry"
              >
                <div class="min-w-0 flex-grow-1">
                  <div class="d-flex align-center flex-wrap ga-1">
                    <span class="font-weight-bold">{{ item.name }}</span>
                    <span class="lpr-badge lpr-badge--blue">v{{ item.version || '0.0.0' }}</span>
                    <span
                      class="lpr-badge"
                      :class="item.hasSource ? 'lpr-badge--emerald' : 'lpr-badge--amber'"
                    >
                      {{ item.hasSource ? '源码目录就绪' : '孤立索引（无源码目录）' }}
                    </span>
                  </div>
                  <div class="lpr-meta-preview__sub">
                    <code>{{ item.plugin_id }}</code>
                    <span v-if="item.author"> · {{ item.author }}</span>
                    <span v-if="item.description"> · {{ item.description }}</span>
                  </div>
                </div>

                <div class="d-flex align-center ga-1 flex-shrink-0">
                  <v-btn
                    size="small"
                    class="lpr-qbtn lpr-qbtn--cyan"
                    @click="openMetadataFromRepoIndex(item.plugin_id)"
                  >
                    可视化编辑
                  </v-btn>
                  <v-btn
                    v-if="repoIndexDoc.writable"
                    size="x-small"
                    variant="text"
                    color="error"
                    icon="mdi-delete-outline"
                    title="从草稿中移除此索引条目"
                    @click="removeRepoIndexEntryDraft(item.plugin_id)"
                  />
                </div>
              </div>

              <div v-if="unindexedSourceDirs.length > 0" class="lpr-dialog-tip lpr-dialog-tip--amber mt-1">
                检测到 <code>plugins.v3/</code> 中有 {{ unindexedSourceDirs.length }} 个源码目录尚未写入
                package.v3.json：
                <code v-for="d in unindexedSourceDirs" :key="d" class="mr-1">{{ d }}</code>
                ，可点击上方「从源码补全」一键收录。
              </div>
            </div>
          </template>
        </div>

        <div class="lpr-modal__footer">
          <span class="lpr-modal__foot-hint">
            保存前严格校验插件 ID、system_version 约束与 1 MB 宿主限制
          </span>
          <v-spacer />
          <v-btn variant="flat" class="lpr-btn-cancel" @click="repoIndexModal = false">关闭</v-btn>
          <v-btn
            variant="flat"
            class="lpr-btn-cta lpr-btn-cta--blue"
            :disabled="repoIndexLoading || !repoIndexDoc.writable || Boolean(repoIndexLiveError)"
            :loading="savingRepoIndex"
            @click="submitSaveRepoIndex"
          >
            <v-icon icon="mdi-content-save-outline" size="15" class="mr-1" />
            保存
          </v-btn>
        </div>
      </div>
    </v-dialog>

    <!-- ==================== 二级拟态弹窗 6：统一风格操作确认弹窗 ==================== -->
    <v-dialog
      v-model="confirmModal.show"
      max-width="460"
      @update:model-value="(val) => !val && resolveConfirmModal(false)"
    >
      <div class="lpr-modal">
        <div class="lpr-modal__header">
          <div class="lpr-modal__avatar" :class="`lpr-modal__avatar--${confirmModalTone}`">
            <v-icon :icon="confirmModalIcon" size="22" />
          </div>
          <div class="lpr-modal__info">
            <div class="lpr-modal__name">{{ confirmModal.title }}</div>
            <div class="lpr-modal__decor">{{ confirmModalSubtitle }}</div>
          </div>
          <v-btn icon variant="text" size="small" @click="resolveConfirmModal(false)">
            <v-icon icon="mdi-close" />
          </v-btn>
        </div>

        <div class="lpr-modal__body">
          <div class="lpr-confirm-box" :class="`lpr-confirm-box--${confirmModalTone}`">
            {{ confirmModal.content }}
          </div>
        </div>

        <div class="lpr-modal__footer">
          <v-btn
            variant="flat"
            class="lpr-btn-cancel"
            @click="resolveConfirmModal(false)"
          >
            {{ confirmModal.cancelText }}
          </v-btn>
          <v-btn
            variant="flat"
            class="lpr-btn-cta"
            :class="`lpr-btn-cta--${confirmModalTone}`"
            @click="resolveConfirmModal(true)"
          >
            <v-icon
              :icon="
                confirmModalTone === 'rose'
                  ? 'mdi-delete-outline'
                  : 'mdi-check-circle-outline'
              "
              size="15"
              class="mr-1"
            />
            {{ confirmModal.confirmText }}
          </v-btn>
        </div>
      </div>
    </v-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import UiSwitch from './UiSwitch.vue'
import { formatBytes, shortRepoName, useHostBridge } from '../utils/hostBridge'

const props = defineProps({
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

const emit = defineEmits(['action', 'switch', 'close', 'layout'])

const {
  apiClient,
  canSelectServerDirectory,
  fallbackSnackbar,
  pluginEndpoint,
  notify,
  selectServerDirectory,
  downloadZipFile,
} = useHostBridge(props)

const initialLoading = ref(true)
const refreshing = ref(false)
const busyKey = ref('')
const backupsSectionRef = ref(null)

let confirmResolver = null
const confirmModal = reactive({
  show: false,
  type: 'warn',
  title: '操作确认',
  content: '',
  confirmText: '确认',
  cancelText: '取消',
})

const confirmModalTone = computed(() => {
  if (confirmModal.type === 'error' || confirmModal.type === 'danger') return 'rose'
  if (confirmModal.type === 'info') return 'blue'
  return 'amber'
})

const confirmModalIcon = computed(() => {
  if (confirmModalTone.value === 'rose') return 'mdi-alert-octagon-outline'
  if (confirmModalTone.value === 'blue') return 'mdi-information-outline'
  return 'mdi-alert-outline'
})

const confirmModalSubtitle = computed(() => {
  if (confirmModalTone.value === 'rose') return '高风险操作 · 执行后不可恢复，请谨慎确认'
  if (confirmModalTone.value === 'blue') return '操作提示 · 请确认是否继续执行'
  return '操作确认 · 请核对以下注意事项'
})

function confirmAction({
  title = '操作确认',
  content = '确定要继续执行此操作吗？',
  type = 'warn',
  confirmText = '确认',
  cancelText = '取消',
} = {}) {
  if (confirmResolver) {
    confirmResolver(false)
    confirmResolver = null
  }
  confirmModal.title = title
  confirmModal.content = content
  confirmModal.type = type
  confirmModal.confirmText = confirmText
  confirmModal.cancelText = cancelText
  confirmModal.show = true
  return new Promise((resolve) => {
    confirmResolver = resolve
  })
}

function resolveConfirmModal(accepted) {
  confirmModal.show = false
  if (confirmResolver) {
    const fn = confirmResolver
    confirmResolver = null
    fn(Boolean(accepted))
  }
}

function showToast(text, type = 'success') {
  notify(type, text)
}

const captureSourceCards = [
  {
    value: 'auto',
    icon: 'mdi-auto-fix',
    title: '自动优选',
    desc: '优先本地仓库，其次运行目录',
  },
  {
    value: 'local_repo',
    icon: 'mdi-folder-pound-outline',
    title: '本地仓库源码',
    desc: '采集 plugins.v3/<id> 目录',
  },
  {
    value: 'runtime',
    icon: 'mdi-play-box-outline',
    title: '宿主运行目录',
    desc: '采集 app/plugins/<id> 目录',
  },
]

const overview = reactive({
  enabled: true,
  default_repo_path: '',
  env_locked: false,
  env_lock_hint: '',
  auto_reload_active: false,
  dev_mode: false,
  plugin_auto_reload: false,
  repo_count: 0,
  total_packages: 0,
  unsynced_count: 0,
  backup_count: 0,
  config: {
    enabled: true,
    default_repo_path: '',
    auto_backup_before_install: true,
    auto_install_after_upload: true,
    backup_retention: 5,
    max_upload_mb: 20,
  },
})

const repos = ref([])
const packages = ref([])
const backupGroups = ref([])
const installedCandidates = ref([])

const hiddenFileInput = ref(null)
const dragOver = ref(false)
const inspecting = ref(false)
const committing = ref(false)
const uploadTargetRepo = ref('')
const inspectData = ref(null)
const lastCommitResult = ref(null)
const commitForm = reactive({
  install_now: true,
  backup_before: true,
  backup_note: '',
})

const selectedRepoPath = ref('')
const pkgSearch = ref('')
const pkgSyncFilter = ref('all')
const repoManagerDialog = ref(false)
const newRepoPathInput = ref('')
const mutatingRepo = ref(false)

const importDialog = ref(false)
const loadingCandidates = ref(false)
const importingPlugin = ref(false)
const importForm = reactive({
  plugin_id: null,
  repo_path: '',
  create_baseline_backup: true,
  rebind_via_host: true,
})

const backupSearch = ref('')
const backupOnlyPinned = ref(false)
const expandedBackupDirs = ref({})
const backupBatchMode = ref(false)
const selectedBackupMap = ref({})
const batchDeletingBackups = ref(false)
const editingNoteId = ref('')
const editingNoteText = ref('')
const snapshotModal = ref(false)
const creatingSnapshot = ref(false)
const snapshotForm = reactive({
  plugin_id: null,
  capture_source: 'auto',
  repo_path: '',
  note: '',
  pinned: false,
})

// ==================== package.v3.json 元数据与全量索引编辑器状态 ====================

const KNOWN_METADATA_KEYS = new Set([
  'name',
  'description',
  'labels',
  'version',
  'icon',
  'author',
  'author_url',
  'level',
  'system_version',
  'release',
  'v3t',
  'history',
])

const metadataModal = ref(false)
const metadataLoading = ref(false)
const savingMetadata = ref(false)
const syncingSingleMeta = ref(false)
const metadataMode = ref('visual')
const metadataSnippetText = ref('{}\n')
const metadataHistoryRows = ref([])
const metadataExtraFields = ref({})
const metadataState = reactive({
  compatible: true,
  compatibility_message: '',
  source_dir_exists: false,
  in_index: false,
})
const metadataForm = reactive({
  plugin_id: '',
  repo_path: '',
  package_generation: 'v3',
  name: '',
  description: '',
  labels: '',
  version: '',
  icon: '',
  author: '',
  author_url: '',
  level: 1,
  system_version: '>=3.0.0',
  release: null,
  v3t: null,
})

const repoIndexModal = ref(false)
const repoIndexLoading = ref(false)
const savingRepoIndex = ref(false)
const syncingAllRepoIndex = ref(false)
const repoIndexTargetPath = ref('')
const repoIndexView = ref('source')
const repoIndexRawJson = ref('{}\n')
const repoIndexSavedRawJson = ref('{}\n')
const repoIndexDoc = reactive({
  repo_path: '',
  index_file: '',
  exists: false,
  writable: true,
  entry_count: 0,
  size_bytes: 0,
  source_dirs: [],
  parse_error: '',
})

const allRepoSelectItems = computed(() => {
  if (!repos.value.length && overview.default_repo_path) {
    return [
      {
        title: `${shortRepoName(overview.default_repo_path)} — ${overview.default_repo_path}`,
        value: overview.default_repo_path,
      },
    ]
  }
  return repos.value.map((r) => ({
    title: `${shortRepoName(r.path)}${r.is_default_managed ? ' [默认]' : ''}${
      r.writable ? '' : ' [只读]'
    } — ${r.path}`,
    value: r.path,
  }))
})

const metadataIndexFilename = computed(() => {
  if (metadataForm.package_generation === 'v1') return 'package.json'
  return `package.${metadataForm.package_generation || 'v3'}.json`
})

const metadataExtraKeys = computed(() => Object.keys(metadataExtraFields.value || {}))

const metadataSnippetError = computed(() => {
  if (!metadataModal.value || metadataMode.value !== 'json') return ''
  try {
    const parsed = JSON.parse(metadataSnippetText.value || '')
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return '单插件元数据片段必须是 JSON 对象（{ ... }）'
    }
    if (!String(parsed.name || '').trim()) return '缺少必填字段：name（插件名称）'
    if (!String(parsed.version || '').trim()) return '缺少必填字段：version（版本号）'
    return ''
  } catch (err) {
    return `JSON 语法错误：${err?.message || err}`
  }
})

const repoIndexDirty = computed(() => repoIndexRawJson.value !== repoIndexSavedRawJson.value)

const repoIndexByteSize = computed(() => {
  if (!repoIndexModal.value) return 0
  try {
    return new Blob([repoIndexRawJson.value || '']).size
  } catch {
    return String(repoIndexRawJson.value || '').length
  }
})

const repoIndexParsedState = computed(() => {
  if (!repoIndexModal.value) {
    return { entries: {}, error: '' }
  }
  const raw = String(repoIndexRawJson.value || '')
  if (!raw.trim()) {
    return { entries: {}, error: 'package.v3.json 内容不能为空' }
  }
  try {
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return { entries: {}, error: '顶层结构必须是 JSON 对象（以插件 ID 为键）' }
    }
    const idRe = /^[A-Za-z][A-Za-z0-9_]*$/
    const lowerSeen = new Map()
    for (const [k, v] of Object.entries(parsed)) {
      if (!idRe.test(k)) {
        return {
          entries: {},
          error: `非法插件 ID 键名："${k}"（须以字母开头且仅包含字母、数字、下划线）`,
        }
      }
      const lk = k.toLowerCase()
      if (lowerSeen.has(lk)) {
        return {
          entries: {},
          error: `存在仅大小写不同的重复插件 ID："${lowerSeen.get(lk)}" 与 "${k}"`,
        }
      }
      lowerSeen.set(lk, k)
      if (!v || typeof v !== 'object' || Array.isArray(v)) {
        return { entries: {}, error: `插件 "${k}" 对应的索引条目必须是 JSON 对象` }
      }
    }
    if (repoIndexByteSize.value > 1024 * 1024) {
      return { entries: parsed, error: '内容超过宿主允许的 1 MB 索引体积上限' }
    }
    return { entries: parsed, error: '' }
  } catch (err) {
    return { entries: {}, error: `JSON 语法错误：${err?.message || err}` }
  }
})

const repoIndexLiveError = computed(() => repoIndexParsedState.value.error)

const repoIndexEntriesList = computed(() => {
  const entries = repoIndexParsedState.value.entries || {}
  const srcSet = new Set((repoIndexDoc.source_dirs || []).map((d) => String(d).toLowerCase()))
  return Object.entries(entries).map(([pid, val]) => ({
    plugin_id: pid,
    name: String(val?.name || pid),
    version: String(val?.version || ''),
    author: String(val?.author || ''),
    description: String(val?.description || ''),
    hasSource: srcSet.has(pid.toLowerCase()),
  }))
})

const unindexedSourceDirs = computed(() => {
  const indexedLowers = new Set(
    Object.keys(repoIndexParsedState.value.entries || {}).map((k) => k.toLowerCase())
  )
  return (repoIndexDoc.source_dirs || []).filter(
    (dir) => !indexedLowers.has(String(dir).toLowerCase())
  )
})

const writableRepoSelectItems = computed(() => {
  const writable = repos.value.filter((r) => r.writable)
  const source = writable.length ? writable : repos.value
  if (!source.length && overview.default_repo_path) {
    return [
      {
        title: `${shortRepoName(overview.default_repo_path)} (${overview.default_repo_path})`,
        value: overview.default_repo_path,
      },
    ]
  }
  return source.map((r) => ({
    title: `${shortRepoName(r.path)}${r.is_default_managed ? ' [默认]' : ''} — ${r.path}`,
    value: r.path,
  }))
})

const importCandidateOptions = computed(() => {
  return installedCandidates.value.map((item) => ({
    title: `${item.plugin_name} (${item.plugin_id}) v${item.plugin_version || '0.0.0'}${
      item.in_local_repo ? ' · 已在本地仓' : ''
    }`,
    value: item.plugin_id,
  }))
})

const selectedImportCandidate = computed(() => {
  if (!importForm.plugin_id) return null
  return (
    installedCandidates.value.find((item) => item.plugin_id === importForm.plugin_id) || null
  )
})

const repoScopedPackages = computed(() => {
  if (!selectedRepoPath.value) return packages.value
  return packages.value.filter((p) => p.repo_path === selectedRepoPath.value)
})

const syncFilterOptions = computed(() => {
  const base = repoScopedPackages.value
  const countOf = (st) => base.filter((p) => p.sync_status === st).length
  const opts = [
    { label: '全部状态', value: 'all', count: base.length, tone: 'emerald' },
    { label: '待同步', value: 'modified', count: countOf('modified'), tone: 'amber' },
    { label: '已同步', value: 'synced', count: countOf('synced'), tone: 'blue' },
    { label: '未安装', value: 'uninstalled', count: countOf('uninstalled'), tone: 'muted' },
  ]
  const incompat = countOf('incompatible')
  if (incompat > 0) {
    opts.push({ label: '不兼容', value: 'incompatible', count: incompat, tone: 'rose' })
  }
  return opts
})

const activeRepoFilterLabel = computed(() => {
  if (!selectedRepoPath.value) return `全部仓库 (${packages.value.length})`
  const matched = repos.value.find((r) => r.path === selectedRepoPath.value)
  const count = matched ? matched.package_count : repoScopedPackages.value.length
  return `${shortRepoName(selectedRepoPath.value)} (${count})`
})

const activeSyncFilterOption = computed(() => {
  return (
    syncFilterOptions.value.find((opt) => opt.value === pkgSyncFilter.value) ||
    syncFilterOptions.value[0]
  )
})

const filteredPackages = computed(() => {
  const kw = String(pkgSearch.value || '').trim().toLowerCase()
  return repoScopedPackages.value.filter((pkg) => {
    if (pkgSyncFilter.value !== 'all' && pkg.sync_status !== pkgSyncFilter.value) {
      return false
    }
    if (!kw) return true
    return [pkg.name, pkg.plugin_id, pkg.author, pkg.labels, pkg.description]
      .filter(Boolean)
      .some((text) => String(text).toLowerCase().includes(kw))
  })
})

const filteredBackupGroups = computed(() => {
  const kw = String(backupSearch.value || '').trim().toLowerCase()
  const out = []
  for (const group of backupGroups.value) {
    const groupMatch =
      !kw ||
      String(group.plugin_name || '').toLowerCase().includes(kw) ||
      String(group.plugin_id || '').toLowerCase().includes(kw)

    const matchedBackups = (group.backups || []).filter((rec) => {
      if (backupOnlyPinned.value && !rec.pinned) return false
      if (groupMatch) return true
      return (
        String(rec.version || '').toLowerCase().includes(kw) ||
        String(rec.note || '').toLowerCase().includes(kw) ||
        String(rec.backup_id || '').toLowerCase().includes(kw)
      )
    })

    if (matchedBackups.length > 0) {
      out.push({
        ...group,
        backups: matchedBackups,
      })
    }
  }
  return out
})

const snapshotPluginOptions = computed(() => {
  const map = new Map()
  for (const pkg of packages.value) {
    map.set(pkg.plugin_id.toLowerCase(), {
      title: `${pkg.name} (${pkg.plugin_id}) — 本地仓 v${pkg.version}`,
      value: pkg.plugin_id,
    })
  }
  for (const cand of installedCandidates.value) {
    const key = cand.plugin_id.toLowerCase()
    if (!map.has(key)) {
      map.set(key, {
        title: `${cand.plugin_name} (${cand.plugin_id}) — 运行态 v${
          cand.plugin_version || '0.0.0'
        }`,
        value: cand.plugin_id,
      })
    }
  }
  return Array.from(map.values())
})

function isHttpIcon(icon) {
  const s = String(icon || '').trim()
  return s.startsWith('http://') || s.startsWith('https://') || s.startsWith('/')
}

function onImgFallback(event) {
  if (event?.target) {
    event.target.style.display = 'none'
  }
}

function actionKindMeta(kind) {
  if (kind === 'new') return { label: '全新入库', tone: 'emerald' }
  if (kind === 'upgrade') return { label: '版本升级', tone: 'blue' }
  if (kind === 'downgrade') return { label: '版本回退', tone: 'amber' }
  return { label: '覆盖重装', tone: 'violet' }
}

function formatDependencySummary(meta) {
  const deps = Array.isArray(meta?.dependencies) ? meta.dependencies : []
  if (deps.length > 0) {
    return `${deps.length} 项 (${deps.slice(0, 2).join(', ')})`
  }
  if (meta?.dependency_manifest === 'pyproject.toml' && meta.requires_python) {
    return `无需额外依赖 · Py ${meta.requires_python}`
  }
  return '无需额外依赖'
}

function formatDependencyTooltip(meta) {
  const parts = []
  if (meta?.dependency_manifest) parts.push(`清单：${meta.dependency_manifest}`)
  if (meta?.requires_python) parts.push(`Python 版本：${meta.requires_python}`)
  const deps = Array.isArray(meta?.dependencies) ? meta.dependencies : []
  if (deps.length > 0) {
    parts.push(`依赖：${deps.join(', ')}`)
  } else {
    parts.push('未声明第三方依赖包')
  }
  return parts.join('\n')
}

function syncBadgeMeta(status) {
  if (status === 'synced') return { label: '已同步', tone: 'emerald' }
  if (status === 'modified') return { label: '待同步', tone: 'amber' }
  if (status === 'incompatible') return { label: '不兼容', tone: 'rose' }
  return { label: '未安装', tone: 'muted' }
}

function focusPackagesFilter(filterVal) {
  pkgSyncFilter.value = filterVal
}

function isBackupGroupExpanded(group) {
  const key = String(group?.dir_name || '').toLowerCase()
  const explicit = expandedBackupDirs.value[key]
  if (typeof explicit === 'boolean') return explicit
  if (String(backupSearch.value || '').trim()) return true
  return false
}

function toggleBackupGroup(group) {
  const key = String(group?.dir_name || '').toLowerCase()
  expandedBackupDirs.value = {
    ...expandedBackupDirs.value,
    [key]: !isBackupGroupExpanded(group),
  }
}

const backupGroupRenderList = computed(() => {
  const selMap = selectedBackupMap.value
  const hasAnySelection = Object.keys(selMap).length > 0
  return filteredBackupGroups.value.map((group) => {
    const list = group.backups || []
    let pinnedCount = 0
    let selectedCount = 0
    for (const rec of list) {
      if (rec.pinned) pinnedCount += 1
      if (hasAnySelection && selMap[backupSelectionKey(rec)]) {
        selectedCount += 1
      }
    }
    const checkState =
      selectedCount === 0
        ? 'none'
        : selectedCount === list.length
        ? 'all'
        : 'partial'
    return {
      group,
      expanded: isBackupGroupExpanded(group),
      pinnedCount,
      checkState,
    }
  })
})

const allBackupGroupsExpanded = computed(() => {
  const items = backupGroupRenderList.value
  return items.length > 0 && items.every((entry) => entry.expanded)
})

function toggleAllBackupGroups() {
  const nextVal = !allBackupGroupsExpanded.value
  const nextMap = { ...expandedBackupDirs.value }
  for (const group of filteredBackupGroups.value) {
    nextMap[String(group.dir_name || '').toLowerCase()] = nextVal
  }
  expandedBackupDirs.value = nextMap
}

function backupSelectionKey(rec) {
  return `${String(rec?.plugin_id || '').toLowerCase()}::${String(rec?.backup_id || '')}`
}

function isBackupSelected(rec) {
  return Boolean(selectedBackupMap.value[backupSelectionKey(rec)])
}

function toggleBackupSelection(rec) {
  const key = backupSelectionKey(rec)
  const next = { ...selectedBackupMap.value }
  if (next[key]) {
    delete next[key]
  } else {
    next[key] = {
      plugin_id: rec.plugin_id,
      backup_id: rec.backup_id,
      pinned: Boolean(rec.pinned),
    }
  }
  selectedBackupMap.value = next
}

function backupGroupCheckState(group) {
  const list = group?.backups || []
  if (list.length === 0) return 'none'
  let count = 0
  for (const rec of list) {
    if (isBackupSelected(rec)) count += 1
  }
  if (count === 0) return 'none'
  if (count === list.length) return 'all'
  return 'partial'
}

function toggleBackupGroupSelection(group) {
  const list = group?.backups || []
  if (list.length === 0) return
  const selectAll = backupGroupCheckState(group) !== 'all'
  const next = { ...selectedBackupMap.value }
  for (const rec of list) {
    const key = backupSelectionKey(rec)
    if (selectAll) {
      next[key] = {
        plugin_id: rec.plugin_id,
        backup_id: rec.backup_id,
        pinned: Boolean(rec.pinned),
      }
    } else {
      delete next[key]
    }
  }
  selectedBackupMap.value = next
}

let batchExitClearTimer = null

function toggleBackupBatchMode() {
  if (batchExitClearTimer) {
    clearTimeout(batchExitClearTimer)
    batchExitClearTimer = null
  }
  const nextMode = !backupBatchMode.value
  if (nextMode) {
    selectedBackupMap.value = {}
  }
  backupBatchMode.value = nextMode
  if (!nextMode) {
    // 等待收起动画结束后再清空勾选映射，避免收起瞬间工具条文本换行/跳动
    batchExitClearTimer = setTimeout(() => {
      batchExitClearTimer = null
      if (!backupBatchMode.value) {
        selectedBackupMap.value = {}
      }
    }, 240)
  }
}

function selectAllVisibleBackups() {
  const next = { ...selectedBackupMap.value }
  for (const group of filteredBackupGroups.value) {
    for (const rec of group.backups || []) {
      next[backupSelectionKey(rec)] = {
        plugin_id: rec.plugin_id,
        backup_id: rec.backup_id,
        pinned: Boolean(rec.pinned),
      }
    }
  }
  selectedBackupMap.value = next
}

function selectVisibleUnpinnedBackups() {
  const next = {}
  for (const group of filteredBackupGroups.value) {
    for (const rec of group.backups || []) {
      if (!rec.pinned) {
        next[backupSelectionKey(rec)] = {
          plugin_id: rec.plugin_id,
          backup_id: rec.backup_id,
          pinned: false,
        }
      }
    }
  }
  selectedBackupMap.value = next
  if (Object.keys(next).length === 0) {
    showToast('当前列表中没有未星标快照', 'info')
  }
}

function clearBackupSelection() {
  selectedBackupMap.value = {}
}

const selectedBackupItems = computed(() => {
  const entries = Object.entries(selectedBackupMap.value)
  if (entries.length === 0) return []
  const validKeys = new Set()
  for (const group of backupGroups.value) {
    for (const rec of group.backups || []) {
      validKeys.add(backupSelectionKey(rec))
    }
  }
  return entries
    .filter(([k]) => validKeys.has(k))
    .map(([, item]) => item)
})

async function handleBatchDeleteBackups() {
  const items = selectedBackupItems.value
  if (items.length === 0) {
    showToast('请先勾选需要删除的快照', 'warning')
    return
  }
  const pinnedCount = items.filter((it) => it.pinned).length
  const content =
    pinnedCount > 0
      ? `即将永久删除选中的 ${items.length} 份调试快照（其中包含 ${pinnedCount} 份「星标锁定」保护快照），删除后不可恢复。确定继续吗？`
      : `即将永久删除选中的 ${items.length} 份调试快照，删除后不可恢复。确定继续吗？`
  const confirmed = await confirmAction({
    type: 'error',
    title: `批量删除 ${items.length} 份调试快照`,
    content,
    confirmText: '确认删除',
  })
  if (!confirmed) return

  batchDeletingBackups.value = true
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('backups/delete'),
      {
        targets: items.map((it) => ({
          plugin_id: it.plugin_id,
          backup_id: it.backup_id,
        })),
      },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast(res.message || `已批量删除 ${items.length} 份快照`, 'success')
      selectedBackupMap.value = {}
      await refreshAll()
      if (backupGroups.value.length === 0) {
        backupBatchMode.value = false
      }
    } else {
      showToast(res?.message || '批量删除快照失败', 'error')
    }
  } catch (err) {
    showToast(`批量删除快照失败：${err?.message || err}`, 'error')
  } finally {
    batchDeletingBackups.value = false
  }
}

async function scrollToBackups(pluginId = '') {
  if (pluginId) {
    backupSearch.value = pluginId
    backupOnlyPinned.value = false
    expandedBackupDirs.value = {
      ...expandedBackupDirs.value,
      [String(pluginId).toLowerCase()]: true,
    }
  }
  await nextTick()
  backupsSectionRef.value?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' })
}

// ==================== 数据加载 ====================

async function refreshAll(manual = false) {
  refreshing.value = true
  try {
    const res = await apiClient.value.get(pluginEndpoint('dashboard'), { feedback: 'silent' })
    if (res?.success && res.data) {
      const {
        overview: ovData,
        repos: repoList,
        packages: pkgList,
        backups: bakList,
      } = res.data
      if (ovData && typeof ovData === 'object') {
        Object.assign(overview, ovData)
        if (!uploadTargetRepo.value) {
          uploadTargetRepo.value = ovData.default_repo_path || ''
        }
      }
      if (Array.isArray(repoList)) {
        repos.value = repoList
        if (
          uploadTargetRepo.value &&
          !repoList.some((r) => r.path === uploadTargetRepo.value) &&
          ovData?.default_repo_path
        ) {
          uploadTargetRepo.value = ovData.default_repo_path
        }
      }
      if (Array.isArray(pkgList)) {
        packages.value = pkgList
      }
      if (Array.isArray(bakList)) {
        backupGroups.value = bakList
      }
      if (manual) showToast('已刷新本地插件仓库与快照状态', 'success')
    } else if (manual) {
      showToast(res?.message || '刷新数据失败', 'error')
    }
  } catch (err) {
    showToast(`刷新数据失败：${err?.message || err}`, 'error')
  } finally {
    refreshing.value = false
    initialLoading.value = false
  }
}

async function ensureCandidatesLoaded() {
  loadingCandidates.value = true
  try {
    const res = await apiClient.value.get(pluginEndpoint('installed_candidates'), {
      feedback: 'silent',
    })
    if (res?.success && Array.isArray(res.data)) {
      installedCandidates.value = res.data
    }
  } catch {
    // 忽略静默加载异常
  } finally {
    loadingCandidates.value = false
  }
}

// ==================== 上传预检与提交 ====================

function triggerHiddenFileInput() {
  if (inspecting.value) return
  hiddenFileInput.value?.click()
}

function handleFileInputChange(event) {
  const file = event?.target?.files?.[0]
  if (event?.target) event.target.value = ''
  if (file) inspectSelectedFile(file)
}

function handleDropFile(event) {
  dragOver.value = false
  if (inspecting.value) return
  const file = event?.dataTransfer?.files?.[0]
  if (file) inspectSelectedFile(file)
}

function resetInspectState() {
  inspectData.value = null
  commitForm.backup_note = ''
}

async function inspectSelectedFile(file) {
  const lower = String(file.name || '').toLowerCase()
  if (!lower.endsWith('.zip') && !lower.endsWith('.py')) {
    showToast('仅支持上传 .zip 插件压缩包或 .py 单文件插件', 'warning')
    return
  }

  inspecting.value = true
  lastCommitResult.value = null
  try {
    const fd = new FormData()
    fd.append('file', file)
    const params = uploadTargetRepo.value ? { repo_path: uploadTargetRepo.value } : undefined
    const res = await apiClient.value.post(pluginEndpoint('packages/inspect'), fd, {
      params,
      feedback: 'silent',
    })
    if (!res?.success || !res.data) {
      showToast(res?.message || '插件包静态预检未通过', 'error')
      return
    }
    inspectData.value = res.data
    const canCommit = res.data.can_commit !== false
    commitForm.install_now = Boolean(
      canCommit && res.data.compatible && (overview.config?.auto_install_after_upload ?? true)
    )
    commitForm.backup_before = Boolean(
      canCommit && (overview.config?.auto_backup_before_install ?? true)
    )
    commitForm.backup_note = ''
  } catch (err) {
    showToast(`上传预检失败：${err?.message || err}`, 'error')
  } finally {
    inspecting.value = false
  }
}

async function submitCommitUpload() {
  if (!inspectData.value?.staging_token) return
  if (inspectData.value.can_commit === false) {
    showToast(
      inspectData.value.block_reason || 'Vue 联邦插件缺少前端构建产物，禁止入库安装',
      'error'
    )
    return
  }
  committing.value = true
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('packages/commit'),
      {
        staging_token: inspectData.value.staging_token,
        repo_path: uploadTargetRepo.value || inspectData.value.target_repo_path,
        install_now: Boolean(commitForm.install_now),
        backup_before: Boolean(commitForm.backup_before),
        backup_note: String(commitForm.backup_note || '').trim(),
      },
      { feedback: 'silent' }
    )
    if (res?.data) {
      lastCommitResult.value = res.data
    }
    if (res?.success) {
      showToast(res.message || '插件已入库安装完成', 'success')
      resetInspectState()
      emit('action')
      await refreshAll()
    } else {
      showToast(res?.message || '插件入库或宿主网关安装失败', 'error')
      await refreshAll()
    }
  } catch (err) {
    showToast(`提交入库失败：${err?.message || err}`, 'error')
  } finally {
    committing.value = false
  }
}

// ==================== 仓库目录管理 ====================

async function pickNewRepoDir() {
  const picked = await selectServerDirectory(newRepoPathInput.value || '')
  if (picked) newRepoPathInput.value = picked
}

async function handleAddRepo() {
  const path = String(newRepoPathInput.value || '').trim()
  if (!path) {
    showToast('请输入要登记的本地插件仓库路径', 'warning')
    return
  }
  const ok = await handleRepoAction({ action: 'add', path, init_structure: true })
  if (ok) newRepoPathInput.value = ''
}

async function handleRepoAction(payload) {
  mutatingRepo.value = true
  try {
    const res = await apiClient.value.post(pluginEndpoint('repos'), payload, {
      feedback: 'silent',
    })
    if (res?.success) {
      showToast(res.message || '本地仓库配置已更新', 'success')
      await refreshAll()
      return true
    }
    showToast(res?.message || '操作本地仓库失败', 'error')
    return false
  } catch (err) {
    showToast(`操作本地仓库失败：${err?.message || err}`, 'error')
    return false
  } finally {
    mutatingRepo.value = false
  }
}

function isLastRegisteredRepo(path) {
  const reg = repos.value.filter((r) => r.registered)
  return reg.length === 0 || reg[reg.length - 1].path === path
}

async function moveRepoOrder(path, delta) {
  const regPaths = repos.value.filter((r) => r.registered).map((r) => r.path)
  const idx = regPaths.indexOf(path)
  const nextIdx = idx + delta
  if (idx < 0 || nextIdx < 0 || nextIdx >= regPaths.length) return
  const swapped = [...regPaths]
  const [item] = swapped.splice(idx, 1)
  swapped.splice(nextIdx, 0, item)
  await handleRepoAction({ action: 'reorder', paths: swapped })
}

async function handleUnregisterRepo(repo) {
  const confirmed = await confirmAction({
    type: 'warn',
    title: '解除本地仓库登记',
    content: `即将从宿主本地插件仓库列表中移除「${repo.path}」的登记记录，不会删除磁盘上的任何插件源码文件。是否继续？`,
    confirmText: '解除登记',
  })
  if (!confirmed) return
  const ok = await handleRepoAction({ action: 'remove', path: repo.path })
  if (ok) {
    if (selectedRepoPath.value === repo.path) selectedRepoPath.value = ''
    if (uploadTargetRepo.value === repo.path) uploadTargetRepo.value = ''
  }
}

async function handleDeleteRepo(repo) {
  const countTip =
    repo.package_count > 0 ? `（当前包含 ${repo.package_count} 个本地插件源码与索引）` : ''
  const diskTip = repo.exists
    ? `并永久删除磁盘目录「${repo.path}」${countTip}`
    : `（磁盘目录「${repo.path}」尚未创建）`
  const confirmed = await confirmAction({
    type: 'error',
    title: `删除本地插件仓库 (${shortRepoName(repo.path)})`,
    content: `即将解除宿主登记${diskTip}，删除后不可恢复；宿主已安装的运行插件实例不受影响。是否确认删除？`,
    confirmText: '确认删除',
  })
  if (!confirmed) return
  const ok = await handleRepoAction({
    action: 'delete',
    path: repo.path,
    delete_files: true,
  })
  if (ok) {
    if (selectedRepoPath.value === repo.path) selectedRepoPath.value = ''
    if (uploadTargetRepo.value === repo.path) uploadTargetRepo.value = ''
    if (repoIndexTargetPath.value === repo.path) repoIndexModal.value = false
  }
}

// ==================== 仓库插件动作 ====================

async function handleInstallRepoPackage(pkg) {
  busyKey.value = `install:${pkg.plugin_id}`
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('packages/install'),
      {
        plugin_id: pkg.plugin_id,
        repo_path: pkg.repo_path,
        package_generation: pkg.package_generation,
        backup_before: Boolean(
          pkg.installed &&
            pkg.sync_status === 'modified' &&
            (overview.config?.auto_backup_before_install ?? true)
        ),
        backup_note: '本地仓库同步覆盖前运行态自动快照',
      },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast(res.message || `已同步安装 ${pkg.name}`, 'success')
      emit('action')
      await refreshAll()
    } else {
      showToast(res?.message || '宿主网关安装失败', 'error')
    }
  } catch (err) {
    showToast(`调用宿主安装失败：${err?.message || err}`, 'error')
  } finally {
    busyKey.value = ''
  }
}

async function handleReloadPackage(pkg) {
  busyKey.value = `reload:${pkg.plugin_id}`
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('packages/reload'),
      { plugin_id: pkg.plugin_id },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast(res.message || `${pkg.name} 热重载成功`, 'success')
      await refreshAll()
    } else {
      showToast(res?.message || '插件热重载未处于活跃态', 'warning')
    }
  } catch (err) {
    showToast(`热重载异常：${err?.message || err}`, 'error')
  } finally {
    busyKey.value = ''
  }
}

async function handleSyncIndexFromAst(pkg) {
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('packages/sync_index'),
      { plugin_id: pkg.plugin_id, repo_path: pkg.repo_path },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast(res.message || '已同步 package.v3.json 索引', 'success')
      await refreshAll()
    } else {
      showToast(res?.message || '同步索引失败', 'error')
    }
  } catch (err) {
    showToast(`同步索引失败：${err?.message || err}`, 'error')
  }
}

async function handleExportReleaseZip(pkg, stripFrontendSrc = false) {
  busyKey.value = `export:${pkg.plugin_id}`
  try {
    const cleanVer = String(pkg.version || '1.0.0').replace(/^[vV]/, '')
    const fallbackName = `${pkg.dir_name}_v${cleanVer}.zip`
    await downloadZipFile(`packages/export/${pkg.plugin_id}`, fallbackName, {
      repo_path: pkg.repo_path,
      generation: pkg.package_generation,
      strip_frontend_src: stripFrontendSrc,
    })
    showToast(`已导出 ${fallbackName}`, 'success')
  } catch (err) {
    showToast(`导出 ZIP 失败：${err?.message || err}`, 'error')
  } finally {
    busyKey.value = ''
  }
}

async function handleDeleteRepoPackage(pkg) {
  const confirmed = await confirmAction({
    type: 'warn',
    title: `从本地仓库移除 ${pkg.name}`,
    content: `即将从本地仓库 (${pkg.repo_path}) 移除 ${pkg.plugin_id} 的源码与索引，并在移除前自动归档一份快照备份；宿主已安装的运行实例不受影响。是否继续？`,
    confirmText: '确认移除',
  })
  if (!confirmed) return

  try {
    const res = await apiClient.value.post(
      pluginEndpoint('packages/delete'),
      {
        plugin_id: pkg.plugin_id,
        repo_path: pkg.repo_path,
        package_generation: pkg.package_generation,
        archive_backup_before_delete: true,
      },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast(res.message || '已从本地仓库移除', 'success')
      await refreshAll()
    } else {
      showToast(res?.message || '移除失败', 'error')
    }
  } catch (err) {
    showToast(`移除失败：${err?.message || err}`, 'error')
  }
}

// ==================== 导入已装插件 ====================

async function openImportInstalledDialog() {
  importForm.repo_path = uploadTargetRepo.value || overview.default_repo_path || ''
  importForm.plugin_id = null
  importDialog.value = true
  await ensureCandidatesLoaded()
}

async function submitImportInstalled() {
  if (!importForm.plugin_id) return
  importingPlugin.value = true
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('packages/import_installed'),
      {
        plugin_id: importForm.plugin_id,
        repo_path: importForm.repo_path || undefined,
        create_baseline_backup: Boolean(importForm.create_baseline_backup),
        rebind_via_host: Boolean(importForm.rebind_via_host),
      },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast(res.message || '已导入至本地插件仓库', 'success')
      importDialog.value = false
      emit('action')
      await refreshAll()
    } else {
      showToast(res?.message || '导入失败', 'error')
    }
  } catch (err) {
    showToast(`导入已装插件失败：${err?.message || err}`, 'error')
  } finally {
    importingPlugin.value = false
  }
}

// ==================== 快照操作 ====================

async function openQuickSnapshotModal(pluginId = '', source = 'auto', repoPath = '') {
  snapshotForm.plugin_id = pluginId || null
  snapshotForm.capture_source = source || 'auto'
  snapshotForm.repo_path = repoPath || uploadTargetRepo.value || ''
  snapshotForm.note = ''
  snapshotForm.pinned = false
  snapshotModal.value = true
  await ensureCandidatesLoaded()
}

async function submitCreateSnapshot() {
  if (!snapshotForm.plugin_id) return
  creatingSnapshot.value = true
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('backups/create'),
      {
        plugin_id: snapshotForm.plugin_id,
        capture_source: snapshotForm.capture_source,
        repo_path: snapshotForm.repo_path || undefined,
        note: String(snapshotForm.note || '').trim(),
        pinned: Boolean(snapshotForm.pinned),
      },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast(res.message || '调试快照已创建', 'success')
      snapshotModal.value = false
      await refreshAll()
    } else {
      showToast(res?.message || '创建快照失败', 'error')
    }
  } catch (err) {
    showToast(`创建快照失败：${err?.message || err}`, 'error')
  } finally {
    creatingSnapshot.value = false
  }
}

async function toggleBackupPin(rec) {
  const nextPinned = !rec.pinned
  try {
    const res = await apiClient.value.put(
      pluginEndpoint('backups/update'),
      {
        plugin_id: rec.plugin_id,
        backup_id: rec.backup_id,
        pinned: nextPinned,
      },
      { feedback: 'silent' }
    )
    if (res?.success) {
      rec.pinned = nextPinned
      showToast(nextPinned ? '已设为星标锁定快照' : '已取消星标锁定', 'success')
    } else {
      showToast(res?.message || '更新星标状态失败', 'error')
    }
  } catch (err) {
    showToast(`更新星标状态失败：${err?.message || err}`, 'error')
  }
}

function startEditNote(rec) {
  editingNoteId.value = rec.backup_id
  editingNoteText.value = rec.note || ''
}

async function saveBackupNote(rec) {
  try {
    const res = await apiClient.value.put(
      pluginEndpoint('backups/update'),
      {
        plugin_id: rec.plugin_id,
        backup_id: rec.backup_id,
        note: String(editingNoteText.value || '').trim(),
      },
      { feedback: 'silent' }
    )
    if (res?.success && res.data) {
      rec.note = res.data.note
      editingNoteId.value = ''
      showToast('快照备注已保存', 'success')
    } else {
      showToast(res?.message || '保存备注失败', 'error')
    }
  } catch (err) {
    showToast(`保存备注失败：${err?.message || err}`, 'error')
  }
}

async function handleRestoreBackup(rec, installViaHost = true) {
  const title = installViaHost
    ? `恢复快照并经宿主网关安装 (${rec.plugin_name} v${rec.version})`
    : `仅将快照回写至本地仓库 (${rec.plugin_name} v${rec.version})`
  const desc = installViaHost
    ? `将自动对当前版本留存保护快照，随后把快照 (${rec.created_at}) 写回本地仓库并通过宿主原生安装流程完成一致性重装。是否继续？`
    : `将先对当前版本留存保护快照，再把该快照源码与索引写回本地插件仓库（暂不触发宿主运行态重装）。是否继续？`

  const confirmed = await confirmAction({
    type: 'info',
    title,
    content: desc,
    confirmText: installViaHost ? '确认恢复安装' : '确认回写仓库',
  })
  if (!confirmed) return

  busyKey.value = installViaHost ? `restore:${rec.backup_id}` : `restore-repo:${rec.backup_id}`
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('backups/restore'),
      {
        plugin_id: rec.plugin_id,
        backup_id: rec.backup_id,
        repo_path: rec.source_repo_path || uploadTargetRepo.value || undefined,
        install_via_host: installViaHost,
        backup_current_before_restore: true,
      },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast(res.message || '快照恢复成功', 'success')
      if (installViaHost) emit('action')
      await refreshAll()
    } else {
      showToast(res?.message || '恢复快照失败', 'error')
      await refreshAll()
    }
  } catch (err) {
    showToast(`恢复快照失败：${err?.message || err}`, 'error')
  } finally {
    busyKey.value = ''
  }
}

async function handleDownloadBackupZip(rec) {
  try {
    await downloadZipFile(
      `backups/download/${rec.plugin_id}/${rec.backup_id}`,
      rec.filename
    )
  } catch (err) {
    showToast(`下载快照失败：${err?.message || err}`, 'error')
  }
}

async function handleDeleteSingleBackup(rec) {
  const warnText = rec.pinned
    ? `该快照处于「星标锁定」保护状态（v${rec.version} · ${
        rec.note || rec.created_at
      }），删除后不可恢复，确定删除吗？`
    : `确定删除快照 ${rec.plugin_name} v${rec.version} (${rec.created_at}) 吗？`
  const confirmed = await confirmAction({
    type: rec.pinned ? 'error' : 'warn',
    title: '删除调试快照',
    content: warnText,
    confirmText: '删除',
  })
  if (!confirmed) return

  try {
    const res = await apiClient.value.post(
      pluginEndpoint('backups/delete'),
      { plugin_id: rec.plugin_id, backup_id: rec.backup_id },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast('快照已删除', 'success')
      await refreshAll()
    } else {
      showToast(res?.message || '删除快照失败', 'error')
    }
  } catch (err) {
    showToast(`删除快照失败：${err?.message || err}`, 'error')
  }
}

async function handleClearUnpinnedBackups(group) {
  const unpinnedCount = (group.backups || []).filter((b) => !b.pinned).length
  if (unpinnedCount === 0) {
    showToast('该插件当前没有未星标快照可清理', 'info')
    return
  }
  const confirmed = await confirmAction({
    type: 'warn',
    title: `清理 ${group.plugin_name} 未星标快照`,
    content: `将清理 ${unpinnedCount} 份未星标快照，所有已星标锁定的重要快照均安全保留。是否继续？`,
    confirmText: '确认清理',
  })
  if (!confirmed) return

  try {
    const res = await apiClient.value.post(
      pluginEndpoint('backups/delete'),
      { plugin_id: group.plugin_id, clear_unpinned: true },
      { feedback: 'silent' }
    )
    if (res?.success) {
      showToast(res.message || '已清理未星标快照', 'success')
      await refreshAll()
    } else {
      showToast(res?.message || '清理失败', 'error')
    }
  } catch (err) {
    showToast(`清理快照失败：${err?.message || err}`, 'error')
  }
}

// ==================== package.v3.json 元数据与全量索引编辑器逻辑 ====================

function buildMetadataObjectFromForm() {
  const historyObj = {}
  for (const row of metadataHistoryRows.value) {
    const key = String(row.version || '').trim()
    if (key) {
      historyObj[key] = String(row.note ?? '')
    }
  }
  const levelNum = Number(metadataForm.level)
  const clampedLevel = Number.isFinite(levelNum) ? Math.max(0, Math.min(99, Math.trunc(levelNum))) : 1
  const out = {
    name: String(metadataForm.name || '').trim(),
    description: String(metadataForm.description || '').trim(),
    labels: String(metadataForm.labels || '').trim(),
    version: String(metadataForm.version || '').trim(),
    icon: String(metadataForm.icon || '').trim(),
    author: String(metadataForm.author || '').trim(),
    level: clampedLevel,
  }
  const authorUrl = String(metadataForm.author_url || '').trim()
  if (authorUrl) out.author_url = authorUrl
  const sysVer = String(metadataForm.system_version || '').trim()
  if (sysVer) out.system_version = sysVer
  if (metadataForm.release !== null && metadataForm.release !== undefined) {
    out.release = Boolean(metadataForm.release)
  }
  if (metadataForm.v3t !== null && metadataForm.v3t !== undefined) {
    out.v3t = Boolean(metadataForm.v3t)
  }
  if (Object.keys(historyObj).length > 0) {
    out.history = historyObj
  }
  for (const [k, v] of Object.entries(metadataExtraFields.value || {})) {
    if (!KNOWN_METADATA_KEYS.has(k)) {
      out[k] = v
    }
  }
  return out
}

function hydrateMetadataFormFromEntry(data) {
  metadataForm.plugin_id = data.plugin_id || ''
  metadataForm.repo_path = data.repo_path || ''
  metadataForm.package_generation = data.package_generation || 'v3'
  metadataForm.name = data.name || ''
  metadataForm.description = data.description || ''
  metadataForm.labels = Array.isArray(data.labels)
    ? data.labels.join(',')
    : String(data.labels || '')
  metadataForm.version = data.version || ''
  metadataForm.icon = data.icon || ''
  metadataForm.author = data.author || ''
  metadataForm.author_url = data.author_url || ''
  metadataForm.level = Number.isFinite(Number(data.level)) ? Number(data.level) : 1
  metadataForm.system_version = data.system_version || ''
  metadataForm.release = typeof data.release === 'boolean' ? data.release : null
  metadataForm.v3t = typeof data.v3t === 'boolean' ? data.v3t : null
  metadataHistoryRows.value = Object.entries(data.history || {}).map(([version, note]) => ({
    version: String(version),
    note: String(note ?? ''),
  }))
  metadataExtraFields.value = { ...(data.extra_fields || {}) }
  metadataState.compatible = Boolean(data.compatible ?? true)
  metadataState.compatibility_message = String(data.compatibility_message || '')
  metadataState.source_dir_exists = Boolean(data.source_dir_exists)
  metadataState.in_index = Boolean(data.in_index)
  metadataSnippetText.value = `${JSON.stringify(buildMetadataObjectFromForm(), null, 2)}\n`
}

function applySnippetToMetadataForm() {
  if (metadataSnippetError.value) {
    showToast(metadataSnippetError.value, 'warning')
    return false
  }
  const parsed = JSON.parse(metadataSnippetText.value)
  const extra = {}
  for (const [k, v] of Object.entries(parsed)) {
    if (!KNOWN_METADATA_KEYS.has(k)) {
      extra[k] = v
    }
  }
  metadataForm.name = String(parsed.name || '').trim()
  metadataForm.description = String(parsed.description || '')
  metadataForm.labels = Array.isArray(parsed.labels)
    ? parsed.labels.join(',')
    : String(parsed.labels || '')
  metadataForm.version = String(parsed.version || '').trim()
  metadataForm.icon = String(parsed.icon || '')
  metadataForm.author = String(parsed.author || '')
  metadataForm.author_url = String(parsed.author_url || '')
  metadataForm.level = Number.isFinite(Number(parsed.level)) ? Number(parsed.level) : 1
  metadataForm.system_version = String(parsed.system_version || '')
  metadataForm.release = typeof parsed.release === 'boolean' ? parsed.release : null
  metadataForm.v3t = typeof parsed.v3t === 'boolean' ? parsed.v3t : null
  metadataHistoryRows.value =
    parsed.history && typeof parsed.history === 'object' && !Array.isArray(parsed.history)
      ? Object.entries(parsed.history).map(([version, note]) => ({
          version: String(version),
          note: String(note ?? ''),
        }))
      : []
  metadataExtraFields.value = extra
  return true
}

function switchMetadataMode(nextMode) {
  if (nextMode === metadataMode.value) return
  if (nextMode === 'json') {
    metadataSnippetText.value = `${JSON.stringify(buildMetadataObjectFromForm(), null, 2)}\n`
    metadataMode.value = 'json'
    return
  }
  if (applySnippetToMetadataForm()) {
    metadataMode.value = 'visual'
  }
}

function toggleMetadataRelease() {
  metadataForm.release = metadataForm.release === true ? null : true
}

function addMetadataHistoryRow() {
  const cleanVer = String(metadataForm.version || '').trim().replace(/^[vV]/, '')
  const candidateVer = cleanVer ? `v${cleanVer}` : ''
  const exists = metadataHistoryRows.value.some((r) => r.version === candidateVer)
  metadataHistoryRows.value.unshift({
    version: exists ? '' : candidateVer,
    note: '',
  })
}

function removeMetadataHistoryRow(idx) {
  metadataHistoryRows.value.splice(idx, 1)
}

function formatMetadataSnippet() {
  try {
    const parsed = JSON.parse(metadataSnippetText.value)
    metadataSnippetText.value = `${JSON.stringify(parsed, null, 2)}\n`
  } catch (err) {
    showToast(`JSON 格式化失败：${err?.message || err}`, 'warning')
  }
}

async function openMetadataModal(pkg) {
  metadataMode.value = 'visual'
  metadataForm.plugin_id = pkg.plugin_id
  metadataForm.repo_path = pkg.repo_path
  metadataForm.package_generation = pkg.package_generation || 'v3'
  metadataModal.value = true
  metadataLoading.value = true
  try {
    const res = await apiClient.value.get(pluginEndpoint('packages/metadata'), {
      params: {
        plugin_id: pkg.plugin_id,
        repo_path: pkg.repo_path,
        generation: pkg.package_generation || 'v3',
      },
      feedback: 'silent',
    })
    if (res?.success && res.data) {
      hydrateMetadataFormFromEntry(res.data)
    } else {
      showToast(res?.message || '读取插件元数据失败', 'error')
      metadataModal.value = false
    }
  } catch (err) {
    showToast(`读取插件元数据失败：${err?.message || err}`, 'error')
    metadataModal.value = false
  } finally {
    metadataLoading.value = false
  }
}

async function syncMetadataFromSourceAst() {
  if (!metadataForm.plugin_id || !metadataForm.repo_path) return
  syncingSingleMeta.value = true
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('packages/sync_index'),
      { plugin_id: metadataForm.plugin_id, repo_path: metadataForm.repo_path },
      { feedback: 'silent' }
    )
    if (!res?.success) {
      showToast(res?.message || '从源码提取元数据失败', 'error')
      return
    }
    const reloadRes = await apiClient.value.get(pluginEndpoint('packages/metadata'), {
      params: {
        plugin_id: metadataForm.plugin_id,
        repo_path: metadataForm.repo_path,
        generation: metadataForm.package_generation || 'v3',
      },
      feedback: 'silent',
    })
    if (reloadRes?.success && reloadRes.data) {
      hydrateMetadataFormFromEntry(reloadRes.data)
    }
    showToast(res.message || '已从 __init__.py 同步元数据', 'success')
    await refreshAll()
    if (repoIndexModal.value && repoIndexTargetPath.value === metadataForm.repo_path) {
      await loadRepoIndexDocument(repoIndexTargetPath.value)
    }
  } catch (err) {
    showToast(`从源码提取元数据失败：${err?.message || err}`, 'error')
  } finally {
    syncingSingleMeta.value = false
  }
}

async function submitSaveMetadata() {
  if (metadataMode.value === 'json' && !applySnippetToMetadataForm()) {
    return
  }
  if (!String(metadataForm.name || '').trim()) {
    showToast('插件名称（name）不能为空', 'warning')
    return
  }
  if (!String(metadataForm.version || '').trim()) {
    showToast('版本号（version）不能为空', 'warning')
    return
  }

  const historyPayload = {}
  for (const row of metadataHistoryRows.value) {
    const k = String(row.version || '').trim()
    if (k) historyPayload[k] = String(row.note ?? '')
  }

  savingMetadata.value = true
  try {
    const res = await apiClient.value.put(
      pluginEndpoint('packages/metadata'),
      {
        plugin_id: metadataForm.plugin_id,
        repo_path: metadataForm.repo_path,
        package_generation: metadataForm.package_generation || 'v3',
        name: String(metadataForm.name || '').trim(),
        description: String(metadataForm.description || '').trim(),
        labels: String(metadataForm.labels || '').trim(),
        version: String(metadataForm.version || '').trim(),
        icon: String(metadataForm.icon || '').trim(),
        author: String(metadataForm.author || '').trim(),
        author_url: String(metadataForm.author_url || '').trim(),
        level: Number.isFinite(Number(metadataForm.level)) ? Number(metadataForm.level) : 1,
        system_version: String(metadataForm.system_version || '').trim(),
        release: metadataForm.release,
        v3t: metadataForm.v3t,
        history: historyPayload,
        extra_fields: metadataExtraFields.value || {},
      },
      { feedback: 'silent' }
    )
    if (res?.success && res.data) {
      hydrateMetadataFormFromEntry(res.data)
      showToast(res.message || '插件元数据已保存', 'success')
      metadataModal.value = false
      await refreshAll()
      if (repoIndexModal.value && repoIndexTargetPath.value === metadataForm.repo_path) {
        await loadRepoIndexDocument(repoIndexTargetPath.value)
      }
    } else {
      showToast(res?.message || '保存插件元数据失败', 'error')
    }
  } catch (err) {
    showToast(`保存插件元数据失败：${err?.message || err}`, 'error')
  } finally {
    savingMetadata.value = false
  }
}

async function openRepoIndexModal(targetRepo = '') {
  const resolved = targetRepo || selectedRepoPath.value || overview.default_repo_path || ''
  repoIndexTargetPath.value = resolved
  repoIndexView.value = 'source'
  repoIndexModal.value = true
  await loadRepoIndexDocument(resolved)
}

async function loadRepoIndexDocument(targetRepo) {
  repoIndexLoading.value = true
  try {
    const params = targetRepo ? { repo_path: targetRepo } : undefined
    const res = await apiClient.value.get(pluginEndpoint('repos/index'), {
      params,
      feedback: 'silent',
    })
    if (res?.success && res.data) {
      repoIndexTargetPath.value = res.data.repo_path
      repoIndexDoc.repo_path = res.data.repo_path
      repoIndexDoc.index_file = res.data.index_file
      repoIndexDoc.exists = Boolean(res.data.exists)
      repoIndexDoc.writable = Boolean(res.data.writable)
      repoIndexDoc.entry_count = Number(res.data.entry_count || 0)
      repoIndexDoc.size_bytes = Number(res.data.size_bytes || 0)
      repoIndexDoc.source_dirs = Array.isArray(res.data.source_dirs) ? res.data.source_dirs : []
      repoIndexDoc.parse_error = String(res.data.parse_error || '')
      repoIndexRawJson.value = res.data.raw_json || '{}\n'
      repoIndexSavedRawJson.value = repoIndexRawJson.value
    } else {
      showToast(res?.message || '读取 package.v3.json 失败', 'error')
    }
  } catch (err) {
    showToast(`读取 package.v3.json 失败：${err?.message || err}`, 'error')
  } finally {
    repoIndexLoading.value = false
  }
}

function formatRepoIndexJson() {
  try {
    const parsed = JSON.parse(repoIndexRawJson.value)
    repoIndexRawJson.value = `${JSON.stringify(parsed, null, 2)}\n`
  } catch (err) {
    showToast(`JSON 格式化失败：${err?.message || err}`, 'warning')
  }
}

function insertCodeTab(event, target) {
  const el = event?.target
  if (!el) return
  const start = el.selectionStart ?? 0
  const end = el.selectionEnd ?? 0
  const current = target === 'metadata' ? metadataSnippetText.value : repoIndexRawJson.value
  const next = `${current.slice(0, start)}  ${current.slice(end)}`
  if (target === 'metadata') {
    metadataSnippetText.value = next
  } else {
    repoIndexRawJson.value = next
  }
  nextTick(() => {
    el.selectionStart = el.selectionEnd = start + 2
  })
}

async function openMetadataFromRepoIndex(pluginId) {
  if (repoIndexDirty.value) {
    showToast('当前 package.v3.json 存在未保存修改，请先保存或重载后再单条可视化编辑', 'warning')
    return
  }
  await openMetadataModal({
    plugin_id: pluginId,
    repo_path: repoIndexDoc.repo_path || repoIndexTargetPath.value,
    package_generation: 'v3',
  })
}

function removeRepoIndexEntryDraft(pluginId) {
  if (repoIndexLiveError.value) {
    showToast('请先修正当前 JSON 语法错误后再移除条目', 'warning')
    return
  }
  const nextEntries = { ...repoIndexParsedState.value.entries }
  delete nextEntries[pluginId]
  repoIndexRawJson.value = `${JSON.stringify(nextEntries, null, 2)}\n`
  showToast(`已从草稿移除 ${pluginId}，点击右下角「保存」生效`, 'info')
}

async function handleSyncAllRepoIndex() {
  const target = repoIndexDoc.repo_path || repoIndexTargetPath.value
  if (!target) return
  if (repoIndexDirty.value) {
    const ok = await confirmAction({
      type: 'warn',
      title: '放弃未保存草稿并从源码补全',
      content: '当前编辑器中有尚未保存的手动修改；执行「从源码补全」将直接读取磁盘并合并 plugins.v3 下所有插件 AST 索引。是否继续？',
      confirmText: '继续补全',
    })
    if (!ok) return
  }

  syncingAllRepoIndex.value = true
  try {
    const res = await apiClient.value.post(
      pluginEndpoint('repos/index/sync_all'),
      { repo_path: target },
      { feedback: 'silent' }
    )
    if (res?.success && res.data) {
      repoIndexDoc.exists = Boolean(res.data.exists)
      repoIndexDoc.writable = Boolean(res.data.writable)
      repoIndexDoc.entry_count = Number(res.data.entry_count || 0)
      repoIndexDoc.size_bytes = Number(res.data.size_bytes || 0)
      repoIndexDoc.source_dirs = Array.isArray(res.data.source_dirs) ? res.data.source_dirs : []
      repoIndexDoc.parse_error = String(res.data.parse_error || '')
      repoIndexRawJson.value = res.data.raw_json || '{}\n'
      repoIndexSavedRawJson.value = repoIndexRawJson.value
      showToast(res.message || '已从源码补全 package.v3.json', 'success')
      await refreshAll()
    } else {
      showToast(res?.message || '从源码补全索引失败', 'error')
    }
  } catch (err) {
    showToast(`从源码补全索引失败：${err?.message || err}`, 'error')
  } finally {
    syncingAllRepoIndex.value = false
  }
}

async function submitSaveRepoIndex() {
  if (repoIndexLiveError.value) {
    showToast(repoIndexLiveError.value, 'warning')
    return
  }
  const target = repoIndexDoc.repo_path || repoIndexTargetPath.value
  if (!target) return

  savingRepoIndex.value = true
  try {
    const res = await apiClient.value.put(
      pluginEndpoint('repos/index'),
      {
        repo_path: target,
        raw_json: repoIndexRawJson.value,
        init_if_missing: true,
      },
      { feedback: 'silent' }
    )
    if (res?.success && res.data) {
      repoIndexDoc.exists = Boolean(res.data.exists)
      repoIndexDoc.writable = Boolean(res.data.writable)
      repoIndexDoc.entry_count = Number(res.data.entry_count || 0)
      repoIndexDoc.size_bytes = Number(res.data.size_bytes || 0)
      repoIndexDoc.source_dirs = Array.isArray(res.data.source_dirs) ? res.data.source_dirs : []
      repoIndexDoc.parse_error = String(res.data.parse_error || '')
      repoIndexRawJson.value = res.data.raw_json || '{}\n'
      repoIndexSavedRawJson.value = repoIndexRawJson.value
      showToast(res.message || 'package.v3.json 已保存', 'success')
      await refreshAll()
    } else {
      showToast(res?.message || '保存 package.v3.json 失败', 'error')
    }
  } catch (err) {
    showToast(`保存 package.v3.json 失败：${err?.message || err}`, 'error')
  } finally {
    savingRepoIndex.value = false
  }
}

onMounted(() => {
  emit('layout', { maxWidth: '80rem' })
  refreshAll()
})

onBeforeUnmount(() => {
  if (batchExitClearTimer) {
    clearTimeout(batchExitClearTimer)
    batchExitClearTimer = null
  }
})
</script>

<style scoped>
.lpr-page {
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 420px;
  font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Inter', sans-serif;
  color: rgba(var(--v-theme-on-surface), 0.85);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  border-radius: 8px;
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.02), rgba(59, 130, 246, 0.03));
}

.lpr-page :deep(.v-btn),
.lpr-modal :deep(.v-btn) {
  transition: transform 0.16s ease, box-shadow 0.16s ease, background-color 0.16s ease,
    border-color 0.16s ease, opacity 0.16s ease;
}

.lpr-page :deep(.lpr-qbtn:not(.v-btn--disabled):hover),
.lpr-modal :deep(.lpr-qbtn:not(.v-btn--disabled):hover),
.lpr-page :deep(.lpr-btn-cta:not(.v-btn--disabled):hover),
.lpr-modal :deep(.lpr-btn-cta:not(.v-btn--disabled):hover),
.lpr-page :deep(.lpr-btn-cancel:not(.v-btn--disabled):hover),
.lpr-modal :deep(.lpr-btn-cancel:not(.v-btn--disabled):hover) {
  transform: translateY(-1px);
}

.lpr-page :deep(.v-btn:not(.v-btn--disabled):active),
.lpr-modal :deep(.v-btn:not(.v-btn--disabled):active) {
  transform: scale(0.98);
}

/* 顶栏 */
.lpr-page .lpr-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 2px;
}

.lpr-page .lpr-skeleton,
.lpr-page .lpr-content {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.lpr-page .lpr-topbar__left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex: 1;
}

.lpr-page .lpr-topbar__right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.lpr-page .lpr-topbar__right :deep(.v-btn-group) {
  flex-wrap: nowrap;
}

.lpr-page .lpr-topbar__icon {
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

.lpr-page .lpr-topbar__title {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.3px;
  color: rgba(var(--v-theme-on-surface), 0.9);
}

.lpr-page .lpr-topbar__sub {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.55);
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lpr-page .lpr-status-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 800;
  line-height: 1.4;
}

.lpr-page .lpr-status-pill--emerald {
  background: rgba(16, 185, 129, 0.16);
  color: #10b981;
}

.lpr-page .lpr-status-pill--amber {
  background: rgba(245, 158, 11, 0.16);
  color: #f59e0b;
}

.lpr-page .lpr-status-pill--muted {
  background: rgba(var(--v-theme-on-surface), 0.08);
  color: rgba(var(--v-theme-on-surface), 0.58);
}

/* 微光骨架屏 */
.lpr-page .lpr-sk-stat {
  min-height: 68px;
}

.lpr-page .lpr-sk {
  position: relative;
  overflow: hidden;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.075);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.035);
}

.lpr-page .lpr-sk::after {
  content: '';
  position: absolute;
  inset: 0;
  transform: translateX(-100%);
  background: linear-gradient(90deg, transparent, rgba(var(--v-theme-surface), 0.46), transparent);
  animation: lpr-shimmer 1.25s infinite;
}

.lpr-page .lpr-sk-icon {
  width: 38px;
  height: 38px;
  border-radius: 12px;
  flex: 0 0 38px;
}

.lpr-page .lpr-sk-line {
  height: 18px;
  margin-top: 6px;
}

.lpr-page .lpr-sk-line--short {
  width: 56%;
  height: 11px;
  margin-top: 0;
}

.lpr-page .lpr-sk-title {
  width: 140px;
  height: 15px;
}

@keyframes lpr-shimmer {
  100% {
    transform: translateX(100%);
  }
}

/* 四维染色玻璃统计卡 */
.lpr-page .lpr-stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.lpr-page .lpr-stat-card {
  display: flex;
  align-items: center;
  gap: 12px;
  border-radius: 14px;
  padding: 12px 14px;
  border: 0.5px solid rgba(var(--v-theme-on-surface), 0.08);
  background: rgba(var(--v-theme-on-surface), 0.03);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.2),
    0 2px 12px rgba(var(--v-theme-on-surface), 0.08);
  cursor: pointer;
  transition: transform 0.18s ease, box-shadow 0.18s ease;
}

.lpr-page .lpr-stat-card:hover {
  transform: translateY(-1px);
  box-shadow: 0 8px 20px rgba(15, 23, 42, 0.12);
}

.lpr-page .lpr-stat-icon {
  width: 38px;
  height: 38px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 38px;
}

.lpr-page .lpr-stat-title {
  font-size: 11px;
  font-weight: 600;
}

.lpr-page .lpr-stat-value {
  font-size: 20px;
  font-weight: 800;
  letter-spacing: -0.5px;
  line-height: 1.15;
}

.lpr-page .lpr-stat--blue {
  background: rgba(59, 130, 246, 0.12);
  border-color: rgba(59, 130, 246, 0.25);
}
.lpr-page .lpr-stat--blue .lpr-stat-icon {
  background: rgba(59, 130, 246, 0.16);
  color: #3b82f6;
}
.lpr-page .lpr-stat--blue .lpr-stat-title {
  color: rgba(59, 130, 246, 0.88);
}
.lpr-page .lpr-stat--blue .lpr-stat-value {
  color: #3b82f6;
}

.lpr-page .lpr-stat--emerald {
  background: rgba(16, 185, 129, 0.12);
  border-color: rgba(16, 185, 129, 0.25);
}
.lpr-page .lpr-stat--emerald .lpr-stat-icon {
  background: rgba(16, 185, 129, 0.16);
  color: #10b981;
}
.lpr-page .lpr-stat--emerald .lpr-stat-title {
  color: rgba(16, 185, 129, 0.88);
}
.lpr-page .lpr-stat--emerald .lpr-stat-value {
  color: #10b981;
}

.lpr-page .lpr-stat--amber {
  background: rgba(245, 158, 11, 0.12);
  border-color: rgba(245, 158, 11, 0.26);
}
.lpr-page .lpr-stat--amber .lpr-stat-icon {
  background: rgba(245, 158, 11, 0.16);
  color: #f59e0b;
}
.lpr-page .lpr-stat--amber .lpr-stat-title {
  color: rgba(245, 158, 11, 0.88);
}
.lpr-page .lpr-stat--amber .lpr-stat-value {
  color: #f59e0b;
}

.lpr-page .lpr-stat--violet {
  background: rgba(139, 92, 246, 0.12);
  border-color: rgba(139, 92, 246, 0.25);
}
.lpr-page .lpr-stat--violet .lpr-stat-icon {
  background: rgba(139, 92, 246, 0.16);
  color: #8b5cf6;
}
.lpr-page .lpr-stat--violet .lpr-stat-title {
  color: rgba(139, 92, 246, 0.88);
}
.lpr-page .lpr-stat--violet .lpr-stat-value {
  color: #8b5cf6;
}

/* 分节卡片（移除大面积 backdrop-filter 避免滚动、折叠与悬停时整卡重绘掉帧） */
.lpr-page .lpr-card {
  background: rgba(var(--v-theme-on-surface), 0.03);
  border-radius: 14px;
  border: 0.5px solid rgba(var(--v-theme-on-surface), 0.08);
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.05);
  overflow: hidden;
}

.lpr-page .lpr-card-title {
  min-height: 44px;
  padding: 9px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 13px;
  font-weight: 700;
  border-bottom: 0.5px solid rgba(var(--v-theme-on-surface), 0.07);
  color: rgba(var(--v-theme-on-surface), 0.86);
}

.lpr-page .lpr-card-title--wrap {
  flex-wrap: wrap;
}

.lpr-page .lpr-card-title--blue {
  background: rgba(59, 130, 246, 0.09);
}

.lpr-page .lpr-card-title--violet {
  background: rgba(139, 92, 246, 0.09);
}

.lpr-page .lpr-card-title--emerald {
  background: rgba(16, 185, 129, 0.09);
}

.lpr-page .lpr-card-title--amber {
  background: rgba(245, 158, 11, 0.1);
}

.lpr-page .lpr-card-sub {
  margin-left: 8px;
  font-size: 11px;
  font-weight: 500;
  color: rgba(var(--v-theme-on-surface), 0.48);
}

.lpr-page .lpr-card-body {
  padding: 14px 16px;
}

/* 顶部等高双栏：外框严格等高，右栏固定间距不拉散，左栏拖拽区自适应撑满 */
.lpr-page .lpr-hero-row {
  display: grid;
  grid-template-columns: minmax(460px, 1.15fr) minmax(340px, 0.85fr);
  gap: 12px;
  align-items: stretch;
}

.lpr-page .lpr-hero-row > .lpr-card {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.lpr-page .lpr-hero-row > .lpr-card > .lpr-card-body {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.lpr-page .lpr-upload-stage {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.lpr-page .lpr-head-pill {
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 800;
}

.lpr-page .lpr-head-pill--blue {
  background: rgba(59, 130, 246, 0.16);
  color: #3b82f6;
}

.lpr-page .lpr-target-bar {
  display: flex;
  align-items: center;
  gap: 10px;
}

.lpr-page .lpr-target-bar__label {
  display: inline-flex;
  align-items: center;
  font-size: 12px;
  font-weight: 700;
  color: rgba(var(--v-theme-on-surface), 0.72);
  white-space: nowrap;
}

.lpr-page .lpr-input :deep(.v-field),
.lpr-modal .lpr-modal-input :deep(.v-field) {
  border-radius: 11px;
  background: rgba(var(--v-theme-surface), 0.82);
  font-size: 12px;
}

/* 拖拽上传区 */
.lpr-page .lpr-dropzone {
  flex: 1;
  min-height: 158px;
  padding: 22px 16px;
  border-radius: 12px;
  border: 1.5px dashed rgba(59, 130, 246, 0.36);
  background: rgba(var(--v-theme-surface), 0.78);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  cursor: pointer;
  transition: transform 0.18s ease, border-color 0.18s ease, background 0.18s ease,
    box-shadow 0.18s ease;
}

.lpr-page .lpr-dropzone:hover,
.lpr-page .lpr-dropzone--over {
  transform: translateY(-1px);
  border-color: #3b82f6;
  background: rgba(59, 130, 246, 0.08);
  box-shadow: 0 8px 20px rgba(59, 130, 246, 0.12);
}

.lpr-page .lpr-dropzone__icon {
  width: 48px;
  height: 48px;
  margin: 0 auto 8px;
  border-radius: 13px;
  background: rgba(59, 130, 246, 0.14);
  color: #3b82f6;
  display: flex;
  align-items: center;
  justify-content: center;
}

.lpr-page .lpr-dropzone__title {
  font-size: 13px;
  font-weight: 800;
  color: rgba(var(--v-theme-on-surface), 0.88);
}

.lpr-page .lpr-dropzone__hint {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.54);
  margin-top: 4px;
}

/* 回执条 */
.lpr-page .lpr-receipt {
  padding: 10px 12px;
  border-radius: 11px;
  background: rgba(16, 185, 129, 0.1);
  border: 1px solid rgba(16, 185, 129, 0.28);
  font-size: 12px;
}

.lpr-page .lpr-receipt--warn {
  border-color: rgba(245, 158, 11, 0.42);
}

.lpr-page .lpr-receipt__sub {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.62);
  margin-top: 3px;
  word-break: break-all;
}

.lpr-page .lpr-receipt__warn {
  font-size: 11px;
  font-weight: 700;
  color: #f59e0b;
  margin-top: 3px;
}

.lpr-page .lpr-inline-x {
  border: none;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.5);
  cursor: pointer;
}

/* AST 预检通行证 */
.lpr-page .lpr-passport {
  flex: 1;
  display: flex;
  flex-direction: column;
  padding: 12px 13px;
  border-radius: 12px;
  background: rgba(var(--v-theme-surface), 0.72);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-page .lpr-passport .lpr-modal-actions {
  margin-top: auto !important;
  padding-top: 12px;
}

.lpr-page .lpr-passport__head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.lpr-page .lpr-avatar,
.lpr-modal .lpr-avatar {
  width: 42px;
  height: 42px;
  border-radius: 11px;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(59, 130, 246, 0.12);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
  flex-shrink: 0;
}

.lpr-page .lpr-avatar--sm,
.lpr-modal .lpr-avatar--sm {
  width: 38px;
  height: 38px;
}

.lpr-page .lpr-avatar img,
.lpr-modal .lpr-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.lpr-page .lpr-passport__name {
  font-size: 14px;
  font-weight: 800;
}

.lpr-page .lpr-passport__meta {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.56);
  margin-top: 2px;
}

.lpr-page .lpr-passport__stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  margin-top: 10px;
}

.lpr-page .lpr-pstat {
  padding: 7px 9px;
  border-radius: 10px;
  background: rgba(var(--v-theme-on-surface), 0.035);
  border: 0.5px solid rgba(var(--v-theme-on-surface), 0.07);
}

.lpr-page .lpr-pstat span {
  display: block;
  font-size: 10px;
  color: rgba(var(--v-theme-on-surface), 0.5);
}

.lpr-page .lpr-pstat b {
  display: block;
  font-size: 11.5px;
  font-weight: 800;
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lpr-page .lpr-dep-chips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
}

.lpr-page .lpr-c-emerald {
  color: #10b981;
}

.lpr-page .lpr-c-rose {
  color: #ef4444;
}

.lpr-page .lpr-switch-pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.lpr-page .lpr-mini-switch {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 11px;
  border-radius: 11px;
  font-size: 12px;
  font-weight: 700;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border: 0.5px solid rgba(var(--v-theme-on-surface), 0.08);
  cursor: pointer;
  transition: background 0.18s ease, border-color 0.18s ease;
}

.lpr-page .lpr-mini-switch--active {
  background: rgba(var(--lpr-accent, 59, 130, 246), 0.09);
  border-color: rgba(var(--lpr-accent, 59, 130, 246), 0.28);
}

.lpr-page .lpr-mini-switch--disabled {
  opacity: 0.52;
  cursor: not-allowed;
}

.lpr-page .lpr-note-collapse {
  display: grid;
  grid-template-rows: 0fr;
  visibility: hidden;
  pointer-events: none;
  transition: grid-template-rows 0.2s cubic-bezier(0.22, 1, 0.36, 1),
    visibility 0s linear 0.2s;
}

.lpr-page .lpr-note-collapse--open {
  grid-template-rows: 1fr;
  visibility: visible;
  pointer-events: auto;
  transition: grid-template-rows 0.2s cubic-bezier(0.22, 1, 0.36, 1),
    visibility 0s linear 0s;
}

.lpr-page .lpr-note-collapse__inner {
  min-height: 0;
  overflow: hidden;
}

.lpr-page .lpr-note-collapse__spacer {
  padding-top: 8px;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.lpr-page .lpr-note-collapse--open .lpr-note-collapse__spacer {
  opacity: 1;
  transition: opacity 0.18s ease 0.03s;
}

/* 右卡固定间距快捷工作流栈 */
.lpr-page .lpr-workflow-stack {
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.lpr-page .lpr-action-card {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 50px;
  padding: 8px 10px;
  border-radius: 11px;
  background: rgba(var(--v-theme-surface), 0.86);
  border: 1px solid rgba(139, 92, 246, 0.16);
  cursor: pointer;
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}

.lpr-page .lpr-action-card:hover {
  transform: translateY(-1px);
  border-color: rgba(139, 92, 246, 0.34);
  box-shadow: 0 6px 14px rgba(15, 23, 42, 0.08);
}

.lpr-page .lpr-action-card__icon {
  width: 32px;
  height: 32px;
  border-radius: 9px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.lpr-page .lpr-action-card__icon--blue {
  background: rgba(59, 130, 246, 0.15);
  color: #3b82f6;
}

.lpr-page .lpr-action-card__icon--cyan {
  background: rgba(14, 165, 233, 0.15);
  color: #0ea5e9;
}

.lpr-page .lpr-action-card__icon--violet {
  background: rgba(139, 92, 246, 0.15);
  color: #8b5cf6;
}

.lpr-page .lpr-action-card__icon--amber {
  background: rgba(245, 158, 11, 0.15);
  color: #f59e0b;
}

.lpr-page .lpr-action-card__main {
  flex: 1;
  min-width: 0;
}

.lpr-page .lpr-action-card__label {
  font-size: 12.5px;
  font-weight: 800;
  color: rgba(var(--v-theme-on-surface), 0.88);
  line-height: 1.2;
}

.lpr-page .lpr-action-card__desc {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.54);
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lpr-page .lpr-repo-bar {
  margin-top: auto;
  display: flex;
  align-items: center;
  padding: 8px 11px;
  border-radius: 10px;
  background: rgba(16, 185, 129, 0.08);
  border: 1px dashed rgba(16, 185, 129, 0.25);
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.72);
}

/* 宝石感半透明快捷染色按钮 */
.lpr-page .lpr-qbtn,
.lpr-modal .lpr-qbtn {
  height: 28px !important;
  min-width: 64px !important;
  padding-inline: 10px !important;
  border-radius: 6px !important;
  font-size: 12px !important;
  font-weight: 600 !important;
  letter-spacing: 0 !important;
  text-transform: none !important;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.1) !important;
}

.lpr-page .lpr-qbtn--blue,
.lpr-modal .lpr-qbtn--blue {
  background: rgba(59, 130, 246, 0.18) !important;
  color: #3b82f6 !important;
  border: 1px solid rgba(59, 130, 246, 0.36) !important;
}

.lpr-page .lpr-qbtn--blue:not(.v-btn--disabled):hover,
.lpr-modal .lpr-qbtn--blue:not(.v-btn--disabled):hover {
  background: rgba(59, 130, 246, 0.26) !important;
  box-shadow: 0 6px 16px rgba(59, 130, 246, 0.2) !important;
}

.lpr-page .lpr-qbtn--cyan,
.lpr-modal .lpr-qbtn--cyan {
  background: rgba(14, 165, 233, 0.18) !important;
  color: #0ea5e9 !important;
  border: 1px solid rgba(14, 165, 233, 0.36) !important;
}

.lpr-page .lpr-qbtn--cyan:not(.v-btn--disabled):hover,
.lpr-modal .lpr-qbtn--cyan:not(.v-btn--disabled):hover {
  background: rgba(14, 165, 233, 0.26) !important;
  box-shadow: 0 6px 16px rgba(14, 165, 233, 0.2) !important;
}

.lpr-page .lpr-qbtn--emerald,
.lpr-modal .lpr-qbtn--emerald {
  background: rgba(16, 185, 129, 0.18) !important;
  color: #10b981 !important;
  border: 1px solid rgba(16, 185, 129, 0.36) !important;
}

.lpr-page .lpr-qbtn--emerald:not(.v-btn--disabled):hover,
.lpr-modal .lpr-qbtn--emerald:not(.v-btn--disabled):hover {
  background: rgba(16, 185, 129, 0.26) !important;
  box-shadow: 0 6px 16px rgba(16, 185, 129, 0.2) !important;
}

.lpr-page .lpr-qbtn--amber,
.lpr-modal .lpr-qbtn--amber {
  background: rgba(245, 158, 11, 0.18) !important;
  color: #f59e0b !important;
  border: 1px solid rgba(245, 158, 11, 0.38) !important;
}

.lpr-page .lpr-qbtn--amber:not(.v-btn--disabled):hover,
.lpr-modal .lpr-qbtn--amber:not(.v-btn--disabled):hover {
  background: rgba(245, 158, 11, 0.26) !important;
  box-shadow: 0 6px 16px rgba(245, 158, 11, 0.2) !important;
}

.lpr-page .lpr-qbtn--violet,
.lpr-modal .lpr-qbtn--violet {
  background: rgba(139, 92, 246, 0.18) !important;
  color: #8b5cf6 !important;
  border: 1px solid rgba(139, 92, 246, 0.38) !important;
}

.lpr-page .lpr-qbtn--violet:not(.v-btn--disabled):hover,
.lpr-modal .lpr-qbtn--violet:not(.v-btn--disabled):hover {
  background: rgba(139, 92, 246, 0.26) !important;
  box-shadow: 0 6px 16px rgba(139, 92, 246, 0.2) !important;
}

.lpr-page .lpr-qbtn--slate,
.lpr-modal .lpr-qbtn--slate {
  background: rgba(var(--v-theme-on-surface), 0.08) !important;
  color: rgba(var(--v-theme-on-surface), 0.78) !important;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.16) !important;
}

.lpr-page .lpr-qbtn--rose,
.lpr-modal .lpr-qbtn--rose {
  background: rgba(239, 68, 68, 0.16) !important;
  color: #ef4444 !important;
  border: 1px solid rgba(239, 68, 68, 0.36) !important;
}

.lpr-page .lpr-qbtn--rose:not(.v-btn--disabled):hover,
.lpr-modal .lpr-qbtn--rose:not(.v-btn--disabled):hover {
  background: rgba(239, 68, 68, 0.24) !important;
  box-shadow: 0 6px 16px rgba(239, 68, 68, 0.2) !important;
}

/* 通用徽章 */
.lpr-page .lpr-badge,
.lpr-modal .lpr-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 800;
  line-height: 1.45;
}

.lpr-page .lpr-badge--blue,
.lpr-modal .lpr-badge--blue {
  background: rgba(59, 130, 246, 0.16);
  color: #3b82f6;
}

.lpr-page .lpr-badge--cyan,
.lpr-modal .lpr-badge--cyan {
  background: rgba(14, 165, 233, 0.16);
  color: #0ea5e9;
}

.lpr-page .lpr-badge--emerald,
.lpr-modal .lpr-badge--emerald {
  background: rgba(16, 185, 129, 0.16);
  color: #10b981;
}

.lpr-page .lpr-badge--amber,
.lpr-modal .lpr-badge--amber {
  background: rgba(245, 158, 11, 0.17);
  color: #f59e0b;
}

.lpr-page .lpr-badge--violet,
.lpr-modal .lpr-badge--violet {
  background: rgba(139, 92, 246, 0.16);
  color: #8b5cf6;
}

.lpr-page .lpr-badge--rose,
.lpr-modal .lpr-badge--rose {
  background: rgba(239, 68, 68, 0.16);
  color: #ef4444;
}

.lpr-page .lpr-badge--muted {
  background: rgba(var(--v-theme-on-surface), 0.09);
  color: rgba(var(--v-theme-on-surface), 0.58);
}

/* 头部筛选胶囊与搜索 */
.lpr-page .lpr-filter-pill {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.11);
  background: rgba(var(--v-theme-surface), 0.78);
  color: rgba(var(--v-theme-on-surface), 0.68);
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease, color 0.16s ease;
}

.lpr-page .lpr-filter-pill--amber {
  background: rgba(245, 158, 11, 0.18);
  border-color: rgba(245, 158, 11, 0.45);
  color: #f59e0b;
}

.lpr-page .lpr-filter-pill--rose {
  background: rgba(239, 68, 68, 0.16);
  border-color: rgba(239, 68, 68, 0.42);
  color: #ef4444;
}

.lpr-page .lpr-drop-trigger {
  height: 30px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 10px;
  border-radius: 9px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.14);
  background: rgba(var(--v-theme-surface), 0.82);
  color: rgba(var(--v-theme-on-surface), 0.78);
  font-size: 11.5px;
  font-weight: 700;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease, color 0.15s ease;
}

.lpr-page .lpr-drop-trigger:hover {
  border-color: rgba(16, 185, 129, 0.42);
  color: rgba(var(--v-theme-on-surface), 0.94);
}

.lpr-page .lpr-drop-trigger--active {
  background: rgba(16, 185, 129, 0.14);
  border-color: rgba(16, 185, 129, 0.42);
  color: #10b981;
}

.lpr-page .lpr-drop-trigger__text {
  max-width: 150px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lpr-page .lpr-drop-trigger__arrow {
  opacity: 0.65;
  margin-left: -2px;
}

.lpr-page .lpr-status-dot,
.lpr-menu .lpr-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  flex-shrink: 0;
}

.lpr-menu .lpr-status-dot--lg {
  width: 8px;
  height: 8px;
  margin-inline: 3px;
}

.lpr-page .lpr-status-dot--emerald,
.lpr-menu .lpr-status-dot--emerald {
  background: #10b981;
}

.lpr-page .lpr-status-dot--blue,
.lpr-menu .lpr-status-dot--blue {
  background: #3b82f6;
}

.lpr-page .lpr-status-dot--amber,
.lpr-menu .lpr-status-dot--amber {
  background: #f59e0b;
}

.lpr-page .lpr-status-dot--rose,
.lpr-menu .lpr-status-dot--rose {
  background: #ef4444;
}

.lpr-page .lpr-status-dot--muted,
.lpr-menu .lpr-status-dot--muted {
  background: rgba(var(--v-theme-on-surface), 0.36);
}

.lpr-menu.lpr-menu--filter {
  min-width: 176px;
}

.lpr-menu .lpr-menu__item--active {
  background: rgba(16, 185, 129, 0.11);
  color: #10b981;
}

.lpr-menu .lpr-menu__count {
  font-size: 11px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
  background: rgba(var(--v-theme-on-surface), 0.07);
  color: rgba(var(--v-theme-on-surface), 0.62);
}

.lpr-menu .lpr-menu__item--active .lpr-menu__count {
  background: rgba(16, 185, 129, 0.18);
  color: #10b981;
}

.lpr-page .lpr-head-search {
  width: 175px;
  min-width: 145px;
}

.lpr-page .lpr-head-search :deep(.v-field) {
  min-height: 30px;
  border-radius: 9px;
  background: rgba(var(--v-theme-surface), 0.8);
  font-size: 12px;
}

.lpr-page .lpr-head-search :deep(.v-field__input) {
  min-height: 30px;
  padding-top: 2px;
  padding-bottom: 2px;
}

/* 插件网格卡片 */
.lpr-page .lpr-pkg-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.lpr-page .lpr-pkg-tile {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 11px 13px;
  border-radius: 12px;
  background: rgba(var(--v-theme-surface), 0.82);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
  contain: layout style;
  transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
}

.lpr-page .lpr-pkg-tile:hover {
  transform: translateY(-1px);
  border-color: rgba(16, 185, 129, 0.32);
  box-shadow: 0 6px 16px rgba(15, 23, 42, 0.08);
}

.lpr-page .lpr-pkg-tile--modified {
  border-color: rgba(245, 158, 11, 0.42);
  background: rgba(245, 158, 11, 0.05);
}

.lpr-page .lpr-pkg-tile__head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.lpr-page .lpr-pkg-tile__name {
  font-size: 13px;
  font-weight: 800;
  color: rgba(var(--v-theme-on-surface), 0.9);
}

.lpr-page .lpr-pkg-tile__sub {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.54);
  margin-top: 2px;
}

.lpr-page .lpr-inline-link {
  border: none;
  padding: 0;
  background: transparent;
  color: #3b82f6;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
}

.lpr-page .lpr-pkg-tile__desc {
  font-size: 11.5px;
  color: rgba(var(--v-theme-on-surface), 0.66);
  line-height: 1.44;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lpr-page .lpr-pkg-tile__err {
  padding: 5px 8px;
  border-radius: 8px;
  font-size: 11px;
  background: rgba(239, 68, 68, 0.12);
  color: #ef4444;
}

.lpr-page .lpr-pkg-tile__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

/* 玻璃拟态下拉操作菜单 */
.lpr-menu {
  min-width: 156px;
  padding: 6px;
  border-radius: 13px;
  background: rgba(var(--v-theme-surface), 0.96);
  backdrop-filter: blur(12px) saturate(140%);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.22);
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Inter', sans-serif;
}

.lpr-menu .lpr-menu__item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 6px 9px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.88);
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.3;
  text-align: left;
  cursor: pointer;
  transition: background 0.14s ease, color 0.14s ease, transform 0.12s ease;
}

.lpr-menu .lpr-menu__item:hover {
  background: rgba(var(--v-theme-on-surface), 0.07);
}

.lpr-menu .lpr-menu__item:active {
  transform: scale(0.98);
}

.lpr-menu .lpr-menu__item--danger {
  color: #ef4444;
}

.lpr-menu .lpr-menu__item--danger:hover {
  background: rgba(239, 68, 68, 0.12);
}

.lpr-menu .lpr-menu__icon {
  width: 24px;
  height: 24px;
  border-radius: 7px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.lpr-menu .lpr-menu__icon--cyan {
  background: rgba(14, 165, 233, 0.16);
  color: #0ea5e9;
}

.lpr-menu .lpr-menu__icon--blue {
  background: rgba(59, 130, 246, 0.16);
  color: #3b82f6;
}

.lpr-menu .lpr-menu__icon--emerald {
  background: rgba(16, 185, 129, 0.16);
  color: #10b981;
}

.lpr-menu .lpr-menu__icon--amber {
  background: rgba(245, 158, 11, 0.16);
  color: #f59e0b;
}

.lpr-menu .lpr-menu__icon--rose {
  background: rgba(239, 68, 68, 0.16);
  color: #ef4444;
}

.lpr-menu .lpr-menu__label {
  flex: 1;
  white-space: nowrap;
}

.lpr-menu .lpr-menu__divider {
  height: 1px;
  margin: 4px 6px;
  background: rgba(var(--v-theme-on-surface), 0.09);
}

/* 空状态 */
.lpr-page .lpr-empty-box {
  padding: 28px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 5px;
  text-align: center;
  color: rgba(var(--v-theme-on-surface), 0.54);
}

.lpr-page .lpr-empty-box__icon {
  width: 44px;
  height: 44px;
  border-radius: 13px;
  background: rgba(var(--v-theme-on-surface), 0.06);
  display: flex;
  align-items: center;
  justify-content: center;
  color: rgba(var(--v-theme-on-surface), 0.45);
}

.lpr-page .lpr-empty-box__title {
  font-size: 13px;
  font-weight: 700;
  color: rgba(var(--v-theme-on-surface), 0.8);
}

.lpr-page .lpr-empty-box small {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.46);
}

/* 调试备份中心 */
.lpr-page .lpr-backups-body {
  max-height: 520px;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 14px 16px;
}

.lpr-page .lpr-bgroup {
  border-radius: 12px;
  background: rgba(var(--v-theme-surface), 0.72);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
  overflow: hidden;
  contain: layout style;
  transition: border-color 0.16s ease;
}

.lpr-page .lpr-bgroup:hover {
  border-color: rgba(245, 158, 11, 0.28);
}

.lpr-page .lpr-bgroup--open {
  border-color: rgba(245, 158, 11, 0.24);
}

.lpr-page .lpr-bgroup__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 9px 12px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.07);
  cursor: pointer;
  user-select: none;
  transition: background 0.15s ease, border-color 0.15s ease;
}

.lpr-page .lpr-bgroup__head:hover {
  background: rgba(var(--v-theme-on-surface), 0.055);
}

.lpr-page .lpr-bgroup__head--collapsed {
  border-bottom-color: transparent;
}

.lpr-page .lpr-bgroup__chevron {
  width: 22px;
  height: 22px;
  border-radius: 6px;
  background: rgba(var(--v-theme-on-surface), 0.06);
  color: rgba(var(--v-theme-on-surface), 0.62);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  transition: transform 0.2s ease, background 0.16s ease, color 0.16s ease;
}

.lpr-page .lpr-bgroup__chevron--open {
  transform: rotate(90deg);
  background: rgba(245, 158, 11, 0.16);
  color: #f59e0b;
}

.lpr-page .lpr-bgroup__avatar {
  width: 26px;
  height: 26px;
  border-radius: 7px;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: rgba(245, 158, 11, 0.13);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
  flex-shrink: 0;
}

.lpr-page .lpr-bgroup__avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.lpr-page .lpr-bgroup__name {
  font-size: 13px;
  font-weight: 800;
}

.lpr-page .lpr-bgroup__id {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.55);
}

.lpr-page .lpr-bgroup__ver {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.5);
}

.lpr-page .lpr-mini-textbtn {
  border: none;
  background: transparent;
  color: #3b82f6;
  font-size: 11.5px;
  font-weight: 700;
  padding: 3px 8px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.14s ease;
}

.lpr-page .lpr-mini-textbtn:hover {
  background: rgba(59, 130, 246, 0.12);
}

.lpr-page .lpr-mini-textbtn--danger {
  color: #ef4444;
}

.lpr-page .lpr-mini-textbtn--danger:hover {
  background: rgba(239, 68, 68, 0.12);
}

.lpr-page .lpr-brow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 9px 12px;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.06);
  transition: background 0.14s ease;
}

.lpr-page .lpr-brow:hover {
  background: rgba(var(--v-theme-on-surface), 0.025);
}

.lpr-page .lpr-brow--selectable {
  cursor: pointer;
}

.lpr-page .lpr-brow--selected {
  background: rgba(239, 68, 68, 0.075);
}

.lpr-page .lpr-brow--selected:hover {
  background: rgba(239, 68, 68, 0.1);
}

.lpr-page .lpr-batch-collapse {
  display: grid;
  grid-template-rows: 0fr;
  visibility: hidden;
  pointer-events: none;
  transition: grid-template-rows 0.22s cubic-bezier(0.22, 1, 0.36, 1),
    visibility 0s linear 0.22s;
}

.lpr-page .lpr-batch-collapse--open {
  grid-template-rows: 1fr;
  visibility: visible;
  pointer-events: auto;
  transition: grid-template-rows 0.22s cubic-bezier(0.22, 1, 0.36, 1),
    visibility 0s linear 0s;
}

.lpr-page .lpr-batch-collapse__inner {
  min-height: 0;
  overflow: hidden;
}

.lpr-page .lpr-batch-collapse__spacer {
  padding-bottom: 12px;
  opacity: 0;
  transform: translateY(-4px);
  transition: opacity 0.16s ease, transform 0.22s cubic-bezier(0.22, 1, 0.36, 1);
}

.lpr-page .lpr-batch-collapse--open .lpr-batch-collapse__spacer {
  opacity: 1;
  transform: translateY(0);
  transition: opacity 0.2s ease 0.03s, transform 0.22s cubic-bezier(0.22, 1, 0.36, 1);
}

.lpr-page .lpr-batch-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 8px 12px;
  border-radius: 11px;
  background: rgba(239, 68, 68, 0.08);
  border: 1px dashed rgba(239, 68, 68, 0.3);
}

.lpr-page .lpr-bgroup__collapse {
  display: grid;
  grid-template-rows: 0fr;
  visibility: hidden;
  transition: grid-template-rows 0.24s cubic-bezier(0.22, 1, 0.36, 1),
    visibility 0s linear 0.24s;
}

.lpr-page .lpr-bgroup__collapse--open {
  grid-template-rows: 1fr;
  visibility: visible;
  transition: grid-template-rows 0.24s cubic-bezier(0.22, 1, 0.36, 1),
    visibility 0s linear 0s;
}

.lpr-page .lpr-bgroup__rows {
  min-height: 0;
  overflow: hidden;
  opacity: 0;
  transition: opacity 0.16s ease;
}

.lpr-page .lpr-bgroup__collapse--open .lpr-bgroup__rows {
  opacity: 1;
  transition: opacity 0.2s ease 0.03s;
}

.lpr-page .lpr-bgroup__lead,
.lpr-page .lpr-brow__lead {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
}

.lpr-page .lpr-chk-slot {
  display: inline-flex;
  align-items: center;
  justify-content: flex-start;
  width: 0;
  margin-right: 0;
  opacity: 0;
  overflow: hidden;
  pointer-events: none;
  transform: scale(0.82);
  transition: width 0.22s cubic-bezier(0.22, 1, 0.36, 1),
    margin-right 0.22s cubic-bezier(0.22, 1, 0.36, 1),
    opacity 0.16s ease,
    transform 0.2s cubic-bezier(0.22, 1, 0.36, 1);
}

.lpr-page .lpr-chk-slot--head.lpr-chk-slot--open {
  width: 18px;
  margin-right: 8px;
  opacity: 1;
  pointer-events: auto;
  transform: scale(1);
}

.lpr-page .lpr-chk-slot--row.lpr-chk-slot--open {
  width: 18px;
  margin-right: 9px;
  opacity: 1;
  pointer-events: auto;
  transform: scale(1);
}

.lpr-page .lpr-batch-bar__count {
  font-size: 12px;
  font-weight: 600;
  color: rgba(var(--v-theme-on-surface), 0.8);
}

.lpr-page .lpr-batch-bar__count b {
  color: #ef4444;
  font-weight: 800;
}

.lpr-page .lpr-chk {
  width: 18px;
  height: 18px;
  border-radius: 5px;
  border: 1.5px solid rgba(var(--v-theme-on-surface), 0.28);
  background: rgba(var(--v-theme-surface), 0.9);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
  transition: background 0.14s ease, border-color 0.14s ease, transform 0.12s ease;
}

.lpr-page .lpr-chk:hover {
  border-color: #ef4444;
}

.lpr-page .lpr-chk--checked,
.lpr-page .lpr-chk--partial {
  background: #ef4444;
  border-color: #ef4444;
}

.lpr-page .lpr-brow:last-child {
  border-bottom: none;
}

.lpr-page .lpr-brow--pinned {
  background: rgba(245, 158, 11, 0.07);
}

.lpr-page .lpr-brow__left {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  flex: 1;
  min-width: 220px;
}

.lpr-page .lpr-star-btn {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.12);
  background: rgba(var(--v-theme-surface), 0.85);
  color: rgba(var(--v-theme-on-surface), 0.45);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
}

.lpr-page .lpr-star-btn--active {
  border-color: rgba(245, 158, 11, 0.48);
  background: rgba(245, 158, 11, 0.16);
  color: #f59e0b;
}

.lpr-page .lpr-brow__time {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.62);
}

.lpr-page .lpr-brow__size {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.45);
}

.lpr-page .lpr-brow__note {
  display: inline-flex;
  align-items: center;
  margin-top: 3px;
  font-size: 11.5px;
  color: rgba(var(--v-theme-on-surface), 0.66);
  cursor: pointer;
}

.lpr-page .lpr-brow__note:hover {
  color: #3b82f6;
}

.lpr-page .lpr-brow__right {
  display: flex;
  align-items: center;
  gap: 6px;
}

/* 虚线提示条 */
.lpr-page .lpr-dashed-tip {
  padding: 8px 12px;
  border-radius: 11px;
  font-size: 11.5px;
  line-height: 1.5;
  display: flex;
  align-items: center;
}

.lpr-page .lpr-dashed-tip--amber {
  background: rgba(245, 158, 11, 0.09);
  border: 1px dashed rgba(245, 158, 11, 0.32);
  color: rgba(var(--v-theme-on-surface), 0.82);
}

.lpr-page .lpr-dashed-tip--rose {
  background: rgba(239, 68, 68, 0.09);
  border: 1px dashed rgba(239, 68, 68, 0.32);
  color: #ef4444;
}

/* ==================== 三段式玻璃拟态弹窗 ==================== */
.lpr-modal {
  display: flex;
  flex-direction: column;
  background: rgba(var(--v-theme-surface), 0.98);
  border-radius: 16px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.11);
  box-shadow: 0 20px 52px rgba(15, 23, 42, 0.26);
  overflow: hidden;
  color: rgba(var(--v-theme-on-surface), 0.88);
  font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Inter', sans-serif;
}

.lpr-modal .lpr-modal__header {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 18px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-modal .lpr-modal__avatar {
  width: 46px;
  height: 46px;
  border-radius: 14px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.lpr-modal .lpr-modal__avatar--blue {
  background: rgba(59, 130, 246, 0.15);
  color: #3b82f6;
}

.lpr-modal .lpr-modal__avatar--cyan {
  background: rgba(14, 165, 233, 0.15);
  color: #0ea5e9;
}

.lpr-modal .lpr-modal__avatar--violet {
  background: rgba(139, 92, 246, 0.15);
  color: #8b5cf6;
}

.lpr-modal .lpr-modal__avatar--amber {
  background: rgba(245, 158, 11, 0.15);
  color: #f59e0b;
}

.lpr-modal .lpr-modal__avatar--rose {
  background: rgba(239, 68, 68, 0.15);
  color: #ef4444;
}

.lpr-modal .lpr-confirm-box {
  padding: 12px 14px;
  border-radius: 12px;
  font-size: 13px;
  line-height: 1.65;
  color: rgba(var(--v-theme-on-surface), 0.84);
  background: rgba(var(--v-theme-on-surface), 0.035);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.09);
}

.lpr-modal .lpr-confirm-box--amber {
  background: rgba(245, 158, 11, 0.07);
  border-color: rgba(245, 158, 11, 0.24);
}

.lpr-modal .lpr-confirm-box--rose {
  background: rgba(239, 68, 68, 0.07);
  border-color: rgba(239, 68, 68, 0.24);
}

.lpr-modal .lpr-confirm-box--blue {
  background: rgba(59, 130, 246, 0.07);
  border-color: rgba(59, 130, 246, 0.24);
}

.lpr-modal .lpr-modal__info {
  flex: 1;
  min-width: 0;
}

.lpr-modal .lpr-modal__name {
  font-size: 15px;
  font-weight: 800;
  color: rgba(var(--v-theme-on-surface), 0.92);
}

.lpr-modal .lpr-modal__decor {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.54);
  margin-top: 2px;
}

.lpr-modal .lpr-modal__body {
  padding: 16px 18px;
  max-height: 62vh;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.lpr-modal .lpr-modal__footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  padding: 12px 18px;
  background: rgba(var(--v-theme-on-surface), 0.025);
  border-top: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-modal .lpr-dialog-tip {
  padding: 9px 12px;
  border-radius: 12px;
  background: rgba(59, 130, 246, 0.09);
  border: 1px dashed rgba(59, 130, 246, 0.24);
  color: rgba(var(--v-theme-on-surface), 0.74);
  font-size: 12px;
  line-height: 1.5;
}

.lpr-modal .lpr-dialog-tip--amber {
  background: rgba(245, 158, 11, 0.09);
  border-color: rgba(245, 158, 11, 0.28);
}

.lpr-modal .lpr-dialog-tip--rose {
  background: rgba(239, 68, 68, 0.1);
  border-color: rgba(239, 68, 68, 0.32);
  color: #ef4444;
}

.lpr-modal .lpr-modal__foot-hint {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.5);
}

.lpr-modal .lpr-modal-loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 40px 16px;
  font-size: 12px;
  color: rgba(var(--v-theme-on-surface), 0.6);
}

/* 元数据可视化与 package.v3.json 源码编辑器 */
.lpr-modal .lpr-meta-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(14, 165, 233, 0.07);
  border: 1px solid rgba(14, 165, 233, 0.2);
}

.lpr-modal .lpr-meta-preview {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex: 1;
}

.lpr-modal .lpr-meta-preview__sub {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.56);
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lpr-modal .lpr-seg-bar {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 3px;
  border-radius: 9px;
  background: rgba(var(--v-theme-on-surface), 0.06);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-modal .lpr-seg-btn {
  border: none;
  background: transparent;
  color: rgba(var(--v-theme-on-surface), 0.66);
  font-size: 11px;
  font-weight: 700;
  padding: 4px 10px;
  border-radius: 6px;
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease, box-shadow 0.16s ease;
}

.lpr-modal .lpr-seg-btn--active {
  background: rgba(14, 165, 233, 0.2);
  color: #0ea5e9;
  box-shadow: 0 1px 4px rgba(14, 165, 233, 0.16);
}

.lpr-modal .lpr-seg-btn--emerald {
  background: rgba(16, 185, 129, 0.2);
  color: #10b981;
}

.lpr-modal .lpr-seg-btn--rose {
  background: rgba(239, 68, 68, 0.2);
  color: #ef4444;
}

.lpr-modal .lpr-meta-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 12px;
}

.lpr-modal .lpr-field-item {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.lpr-modal .lpr-field-label {
  font-size: 11.5px;
  font-weight: 700;
  color: rgba(var(--v-theme-on-surface), 0.74);
}

.lpr-modal .lpr-field-label span {
  color: #ef4444;
}

.lpr-modal .lpr-meta-toggles {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.lpr-modal .lpr-v3t-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border: 0.5px solid rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-modal .lpr-history-panel {
  padding: 11px 12px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.025);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-modal .lpr-history-panel__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.lpr-modal .lpr-history-empty {
  padding: 16px 12px;
  text-align: center;
  font-size: 11.5px;
  color: rgba(var(--v-theme-on-surface), 0.52);
  border: 1px dashed rgba(var(--v-theme-on-surface), 0.12);
  border-radius: 10px;
  margin-top: 8px;
}

.lpr-modal .lpr-history-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.lpr-modal .lpr-history-ver {
  width: 126px;
  flex: 0 0 126px;
}

.lpr-modal .lpr-code-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}

.lpr-modal .lpr-code-bar__hint {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.55);
}

.lpr-modal .lpr-code-editor {
  width: 100%;
  min-height: 280px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.14);
  background: rgba(var(--v-theme-on-surface), 0.04);
  color: rgba(var(--v-theme-on-surface), 0.92);
  font-family: ui-monospace, SFMono-Regular, 'Cascadia Code', Consolas, monospace;
  font-size: 12px;
  line-height: 1.55;
  tab-size: 2;
  resize: vertical;
  outline: none;
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}

.lpr-modal .lpr-code-editor:focus {
  border-color: rgba(59, 130, 246, 0.55);
  box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.16);
}

.lpr-modal .lpr-code-editor--tall {
  min-height: 350px;
}

.lpr-modal .lpr-index-top {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.lpr-modal .lpr-index-status {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-modal .lpr-index-status__left {
  min-width: 0;
  flex: 1;
}

.lpr-modal .lpr-index-path {
  display: block;
  font-size: 11.5px;
  font-weight: 700;
  color: rgba(var(--v-theme-on-surface), 0.84);
  word-break: break-all;
}

.lpr-modal .lpr-index-entry {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 11px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-modal .lpr-form-block__label {
  font-size: 12px;
  font-weight: 700;
  color: rgba(var(--v-theme-on-surface), 0.76);
  margin-bottom: 7px;
}

.lpr-modal .lpr-add-repo-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.lpr-modal .lpr-repo-card {
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border: 1px solid rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-modal .lpr-repo-card__top {
  display: flex;
  align-items: center;
  gap: 8px;
}

.lpr-modal .lpr-repo-card__path {
  font-size: 12px;
  font-weight: 700;
  word-break: break-all;
}

.lpr-modal .lpr-repo-card__bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed rgba(var(--v-theme-on-surface), 0.08);
}

.lpr-modal .lpr-repo-card__stat {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.54);
}

.lpr-modal .lpr-preview-card {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(139, 92, 246, 0.08);
  border: 1px solid rgba(139, 92, 246, 0.24);
  font-size: 12.5px;
}

.lpr-modal .lpr-preview-card__sub {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.58);
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lpr-modal .lpr-modal-switch {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), 0.03);
  border: 0.5px solid rgba(var(--v-theme-on-surface), 0.08);
  cursor: pointer;
  transition: background 0.18s ease, border-color 0.18s ease;
}

.lpr-modal .lpr-modal-switch--active {
  background: rgba(var(--lpr-accent, 59, 130, 246), 0.09);
  border-color: rgba(var(--lpr-accent, 59, 130, 246), 0.26);
}

.lpr-modal .lpr-modal-switch__title {
  font-size: 12.5px;
  font-weight: 700;
  color: rgba(var(--v-theme-on-surface), 0.9);
}

.lpr-modal .lpr-modal-switch__desc {
  font-size: 11px;
  color: rgba(var(--v-theme-on-surface), 0.54);
  margin-top: 2px;
  line-height: 1.4;
}

.lpr-modal .lpr-source-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.lpr-modal .lpr-source-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  text-align: left;
  padding: 10px 11px;
  border-radius: 11px;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.1);
  background: rgba(var(--v-theme-on-surface), 0.025);
  color: rgba(var(--v-theme-on-surface), 0.72);
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease, color 0.16s ease,
    box-shadow 0.16s ease;
}

.lpr-modal .lpr-source-card:hover {
  border-color: rgba(245, 158, 11, 0.4);
}

.lpr-modal .lpr-source-card--active {
  border-color: rgba(245, 158, 11, 0.55);
  background: rgba(245, 158, 11, 0.1);
  color: #f59e0b;
  box-shadow: 0 0 0 1px rgba(245, 158, 11, 0.22);
}

.lpr-modal .lpr-source-card__title {
  font-size: 12px;
  font-weight: 800;
  color: rgba(var(--v-theme-on-surface), 0.9);
}

.lpr-modal .lpr-source-card__desc {
  font-size: 10.5px;
  color: rgba(var(--v-theme-on-surface), 0.54);
  margin-top: 2px;
  line-height: 1.35;
}

/* 弹窗底部统一按钮 */
.lpr-page .lpr-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.lpr-page .lpr-btn-cancel,
.lpr-page .lpr-btn-cta,
.lpr-modal .lpr-btn-cancel,
.lpr-modal .lpr-btn-cta {
  height: 32px !important;
  min-width: 72px !important;
  border-radius: 6px !important;
  font-size: 12.5px !important;
  font-weight: 600 !important;
  letter-spacing: 0 !important;
  text-transform: none !important;
  padding-inline: 14px !important;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08) !important;
}

.lpr-page .lpr-btn-cancel,
.lpr-modal .lpr-btn-cancel {
  background: rgba(var(--v-theme-on-surface), 0.07) !important;
  color: rgba(var(--v-theme-on-surface), 0.74) !important;
  border: 1px solid rgba(var(--v-theme-on-surface), 0.16) !important;
}

.lpr-page .lpr-btn-cancel:not(.v-btn--disabled):hover,
.lpr-modal .lpr-btn-cancel:not(.v-btn--disabled):hover {
  background: rgba(var(--v-theme-on-surface), 0.12) !important;
}

.lpr-page .lpr-btn-cta--blue,
.lpr-modal .lpr-btn-cta--blue {
  background: rgba(59, 130, 246, 0.18) !important;
  color: #3b82f6 !important;
  border: 1px solid rgba(59, 130, 246, 0.36) !important;
}

.lpr-page .lpr-btn-cta--blue:not(.v-btn--disabled):hover,
.lpr-modal .lpr-btn-cta--blue:not(.v-btn--disabled):hover {
  background: rgba(59, 130, 246, 0.26) !important;
  box-shadow: 0 6px 16px rgba(59, 130, 246, 0.2) !important;
}

.lpr-modal .lpr-btn-cta--cyan {
  background: rgba(14, 165, 233, 0.18) !important;
  color: #0ea5e9 !important;
  border: 1px solid rgba(14, 165, 233, 0.36) !important;
}

.lpr-modal .lpr-btn-cta--cyan:not(.v-btn--disabled):hover {
  background: rgba(14, 165, 233, 0.26) !important;
  box-shadow: 0 6px 16px rgba(14, 165, 233, 0.2) !important;
}

.lpr-modal .lpr-btn-cta--violet {
  background: rgba(139, 92, 246, 0.18) !important;
  color: #8b5cf6 !important;
  border: 1px solid rgba(139, 92, 246, 0.38) !important;
}

.lpr-modal .lpr-btn-cta--violet:not(.v-btn--disabled):hover {
  background: rgba(139, 92, 246, 0.26) !important;
  box-shadow: 0 6px 16px rgba(139, 92, 246, 0.2) !important;
}

.lpr-modal .lpr-btn-cta--amber {
  background: rgba(245, 158, 11, 0.18) !important;
  color: #f59e0b !important;
  border: 1px solid rgba(245, 158, 11, 0.38) !important;
}

.lpr-modal .lpr-btn-cta--amber:not(.v-btn--disabled):hover {
  background: rgba(245, 158, 11, 0.26) !important;
  box-shadow: 0 6px 16px rgba(245, 158, 11, 0.2) !important;
}

.lpr-modal .lpr-btn-cta--rose {
  background: rgba(239, 68, 68, 0.18) !important;
  color: #ef4444 !important;
  border: 1px solid rgba(239, 68, 68, 0.38) !important;
}

.lpr-modal .lpr-btn-cta--rose:not(.v-btn--disabled):hover {
  background: rgba(239, 68, 68, 0.26) !important;
  box-shadow: 0 6px 16px rgba(239, 68, 68, 0.2) !important;
}

.lpr-modal .lpr-btn-field {
  height: 38px !important;
}

.lpr-page .lpr-qbtn.v-btn--disabled,
.lpr-modal .lpr-qbtn.v-btn--disabled,
.lpr-page .lpr-btn-cta.v-btn--disabled,
.lpr-modal .lpr-btn-cta.v-btn--disabled {
  opacity: 0.45 !important;
  filter: grayscale(0.4);
  box-shadow: none !important;
  cursor: not-allowed !important;
}

@media (max-width: 1080px) {
  .lpr-page .lpr-hero-row,
  .lpr-page .lpr-pkg-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 960px) {
  .lpr-page .lpr-stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 600px) {
  .lpr-page {
    padding: 14px;
  }

  .lpr-page .lpr-topbar {
    align-items: flex-start;
    gap: 10px;
  }

  .lpr-page .lpr-topbar__right :deep(.v-btn) {
    min-width: 36px !important;
    padding-inline: 0 !important;
  }

  .lpr-page .lpr-passport__stats,
  .lpr-page .lpr-switch-pair,
  .lpr-modal .lpr-source-grid,
  .lpr-modal .lpr-meta-grid,
  .lpr-modal .lpr-meta-toggles {
    grid-template-columns: 1fr;
  }

  .lpr-modal .lpr-modal__foot-hint {
    display: none;
  }

  .lpr-page .lpr-head-search {
    width: 100%;
  }
}
</style>
