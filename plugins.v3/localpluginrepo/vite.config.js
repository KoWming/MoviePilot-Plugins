import fs from 'fs'
import path from 'path'
import { fileURLToPath } from 'url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import federation from '@originjs/vite-plugin-federation'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)

/**
 * 构建收尾钩子：从 dist/assets/remoteEntry.js 出发做可达性分析，
 * 自动剔除仅服务于本地开发预览的 dist/index.html 与独立入口巨型 bundle，
 * 确保无论本地 build-zip.js 还是 CI 发布包均只保留纯净的联邦远程产物。
 */
function pruneStandaloneDevAssets() {
  return {
    name: 'prune-standalone-dev-assets',
    apply: 'build',
    closeBundle() {
      const distDir = path.join(__dirname, 'dist')
      const assetsDir = path.join(distDir, 'assets')
      const remoteEntryPath = path.join(assetsDir, 'remoteEntry.js')
      if (!fs.existsSync(remoteEntryPath)) return

      const indexHtml = path.join(distDir, 'index.html')
      if (fs.existsSync(indexHtml)) {
        fs.unlinkSync(indexHtml)
      }

      const reachable = new Set(['remoteEntry.js'])
      const queue = ['remoteEntry.js']
      const refRegex = /['"](?:\.\/)?([A-Za-z0-9_.-]+\.(?:js|css))['"]/g

      while (queue.length > 0) {
        const current = queue.shift()
        const fullPath = path.join(assetsDir, current)
        if (!fs.existsSync(fullPath) || !current.endsWith('.js')) continue
        const content = fs.readFileSync(fullPath, 'utf-8')
        let match
        while ((match = refRegex.exec(content)) !== null) {
          const dep = match[1]
          if (fs.existsSync(path.join(assetsDir, dep)) && !reachable.has(dep)) {
            reachable.add(dep)
            queue.push(dep)
          }
        }
      }

      for (const file of fs.readdirSync(assetsDir)) {
        if (!reachable.has(file)) {
          fs.rmSync(path.join(assetsDir, file), { recursive: true, force: true })
        }
      }
    },
  }
}

export default defineConfig({
  plugins: [
    vue(),
    federation({
      name: 'LocalPluginRepo',
      filename: 'remoteEntry.js',
      exposes: {
        './Page': './src/components/Page.vue',
        './Config': './src/components/Config.vue',
      },
      shared: {
        vue: {
          requiredVersion: false,
          generate: false,
        },
        vuetify: {
          requiredVersion: false,
          generate: false,
          singleton: true,
        },
        'vuetify/styles': {
          requiredVersion: false,
          generate: false,
          singleton: true,
        },
      },
      format: 'esm',
    }),
    pruneStandaloneDevAssets(),
  ],
  build: {
    target: 'esnext',
    minify: false,
    cssCodeSplit: false,
    outDir: 'dist',
    assetsDir: 'assets',
    emptyOutDir: true,
  },
  css: {
    postcss: {
      plugins: [
        {
          postcssPlugin: 'internal:charset-removal',
          AtRule: {
            charset: (atRule) => {
              if (atRule.name === 'charset') {
                atRule.remove()
              }
            },
          },
        },
        {
          postcssPlugin: 'vuetify-filter',
          Root(root) {
            root.walkRules((rule) => {
              const sourceFile = rule.source?.input?.file || ''
              if (
                sourceFile.includes('/node_modules/vuetify/') ||
                sourceFile.includes('\\node_modules\\vuetify\\') ||
                sourceFile.includes('/node_modules/@mdi/') ||
                sourceFile.includes('\\node_modules\\@mdi\\')
              ) {
                rule.remove()
                return
              }
              if (
                rule.selector &&
                (rule.selector.startsWith('.v-') ||
                  rule.selector.startsWith('.mdi-') ||
                  rule.selector.startsWith(':root') ||
                  rule.selector.startsWith('html') ||
                  rule.selector.startsWith('body'))
              ) {
                rule.remove()
              }
            })
          },
        },
      ],
    },
  },
  server: {
    port: 5026,
    cors: true,
    origin: 'http://localhost:5026',
  },
})
