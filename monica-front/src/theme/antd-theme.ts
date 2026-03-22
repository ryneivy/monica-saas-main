// antd-mobile 5.x does not support a theme prop on ConfigProvider.
// Theming is done via CSS custom properties in index.css instead.
// This file is kept as a reference for the design tokens.
export const antdCssVars: Record<string, string> = {
  '--adm-color-primary': '#ec4899',
  '--adm-color-success': '#34d399',
  '--adm-color-danger': '#f43f5e',
  '--adm-color-warning': '#fbbf24',
  '--adm-color-weak': '#9f7aea',
  '--adm-color-light': '#fce7f3',
  '--adm-color-text': '#4a2040',
  '--adm-color-text-secondary': '#9f7aea',
  '--adm-font-size-main': '14px',
}
