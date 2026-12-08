import fs from 'fs'
import path from 'path'
import { fileURLToPath } from 'url'
import archiver from 'archiver'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const initFilePath = path.join(__dirname, '__init__.py')

function getPluginZipBaseName() {
  if (!fs.existsSync(initFilePath)) {
    throw new Error('缺少必需文件: __init__.py')
  }

  const initContent = fs.readFileSync(initFilePath, 'utf-8')
  const pluginClassMatch = initContent.match(
    /^class\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(_PluginBase\)\s*:/m
  )

  if (!pluginClassMatch) {
    throw new Error('无法从 __init__.py 中解析 _PluginBase 子类名称')
  }

  return pluginClassMatch[1].toLowerCase()
}

const pluginZipBaseName = getPluginZipBaseName()
const zipFileName = `${pluginZipBaseName}.zip`
const outputFilePath = path.join(__dirname, zipFileName)

if (fs.existsSync(outputFilePath)) {
  fs.unlinkSync(outputFilePath)
}

const output = fs.createWriteStream(outputFilePath)
const archive = archiver('zip', {
  zlib: { level: 9 },
})

output.on('close', () => {
  console.log(`\n\x1b[32m[打包成功]\x1b[0m 已生成插件安装包: ${outputFilePath}`)
  console.log(`\x1b[36m文件大小:\x1b[0m ${(archive.pointer() / 1024).toFixed(2)} KB`)
  console.log('可以直接在 MoviePilot 插件页面上传此 ZIP 文件。\n')
})

archive.on('warning', (err) => {
  if (err.code === 'ENOENT') {
    console.warn('\x1b[33m[打包警告]\x1b[0m', err.message)
  } else {
    throw err
  }
})

archive.on('error', (err) => {
  console.error('\x1b[31m[打包失败]\x1b[0m', err)
  throw err
})

archive.pipe(output)

function addRequiredFile(fileName) {
  const filePath = path.join(__dirname, fileName)
  if (!fs.existsSync(filePath)) {
    throw new Error(`缺少必需文件: ${fileName}`)
  }
  archive.file(filePath, { name: fileName })
}

// 1. 添加插件根目录唯一入口 __init__.py（及可选 requirements.txt / pyproject.toml）
addRequiredFile('__init__.py')
for (const depFile of ['requirements.txt', 'pyproject.toml']) {
  const depPath = path.join(__dirname, depFile)
  if (fs.existsSync(depPath)) {
    archive.file(depPath, { name: depFile })
  }
}

// 2. 添加二级核心模块目录 core/（仅打包 .py 源码，剔除 __pycache__ 与编译缓存）
const coreDir = path.join(__dirname, 'core')
if (!fs.existsSync(coreDir)) {
  throw new Error('缺少后端二级模块目录: core/')
}
archive.glob('**/*.py', { cwd: coreDir, ignore: ['**/__pycache__/**'] }, { prefix: 'core' })
console.log('已将 core/ 二级后端模块加入压缩包...')

// 3. 添加前端模块联邦编译产物 dist/assets/（剔除无关的 index.html 与开发配置）
const distAssetsDir = path.join(__dirname, 'dist', 'assets')
const remoteEntryPath = path.join(distAssetsDir, 'remoteEntry.js')
if (!fs.existsSync(remoteEntryPath)) {
  throw new Error('缺少前端联邦入口 dist/assets/remoteEntry.js，请先执行 npm run build:web')
}
archive.directory(distAssetsDir, 'dist/assets')
console.log('已将 dist/assets/ 模块联邦编译产物加入压缩包...')

archive.finalize()
