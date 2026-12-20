import js from '@eslint/js'
import vue from 'eslint-plugin-vue'
import globals from 'globals'

export default [
  { ignores: ['node_modules/**'] },
  js.configs.recommended,
  ...vue.configs['flat/essential'],
  { files: ['**/*.{js,vue}'], languageOptions: { globals: { ...globals.browser, ...globals.node } } },
  { files: ['src/views/**/*.vue'], rules: { 'vue/multi-word-component-names': 'off' } },
]
